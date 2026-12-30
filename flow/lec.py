#!/usr/bin/env python3
"""Formal comparison of two netlists of one block, for all inputs and all states: what the synthesis wrote against what the layout ended with
(sizes, buffers, clock tree, repairs of timing and routing lie between them).

  lec.py <first.v> <second.v> <top> <report.json> [planted faults] [seed]      in the container of OpenROAD-flow-scripts
Every flip-flop, clock gate, memory and hard macro is cut out: what it gives is an input of the comparison, what it gets is an output, under
the same names in both. In between every output must be the same function (abc cec: proof, not random patterns). The clock pins too: each
flip-flop must hang on the same clock gate in both. A register must be the same kind of cell in both, no function may hang on a net that nothing drives. Libraries: functions of the kit's gates; /rams and /macros only as black boxes.
Planted faults: in copies of the second netlist one gate becomes another one, one pin gets a constant or hangs on nothing, two nets change places, a clock pin goes to another clock,
a flip-flop to the other edge or a copied clock gate to another enable; every one must be found. "neutral": abc proves the copy equal to the first netlist, so the function did not change.
"equal" is true only when every single function has been proved; "decided_by" says how, and after "on trust" what the proof itself rests on. The ways, one after another: a sweep that joins equal gates; random values, which show
most differences; for each function that is left tables of all values of a few signals in front of it, a decision diagram, the solver alone, all values of its inputs case by case; at last the solver on everything at once (cec).
flow/test_lec.py tests this script: run it after every change here."""
import collections
import concurrent.futures
import functools
import json
import os
import random
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time

TOOLS = os.environ.get("LEC_TOOLS", "/OpenROAD-flow-scripts/tools/install/yosys/bin"); LIB = os.environ.get("LEC_LIB", "/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t")      # another place: flow/test_lec.py
CELL = re.compile(r"^\s*(\w+)\s+(\\\S+|\w+)\s*\(\s*(\..*?)\)\s*;", re.S | re.M); PIN = re.compile(r"\.(\w+)\s*\(\s*([^()]*?)\s*\)")
SEQ = re.compile(r"^(DFF|DLL|DHL|DLH|ICG|SDF)"); BOX = "read_liberty -lib -ignore_miss_func -overwrite "
COPY = re.compile(r"splitgate_(.+)_\d+|clone_\d+_(.+)|(.+)_s\d+")                    # how split_gates.tcl and the layout tool name a copy of a gate
# OpenROAD may put the split gate in its source hierarchy and repeat the
# full name inside it. Only accept the same enclosing path on both sides.
SCOPED_COPY = re.compile(r"(?P<scope>.+\.)splitgate_(?P<source>(?P=scope)[^.]+)_\d+")
TWINS = {"NAND2": "NOR2", "NOR2": "NAND2", "AND2": "OR2", "OR2": "AND2", "XOR2": "XNOR2", "XNOR2": "XOR2", "NAND3": "NOR3", "NOR3": "NAND3", "AND3": "OR3", "OR3": "AND3", "AOI21": "OAI21", "OAI21": "AOI21", "AO21": "OA21", "OA21": "AO21", "AOI22": "OAI22", "OAI22": "AOI22", "AO22": "OA22", "OA22": "AO22"}
TRUST = ["yosys (reading of the netlists, aigmap)", "abc", "the functions in the kit's Liberty files"]
MANY = 20                                                               # so many functions that differ, or that stay open, are enough: the rest is not tried
ROWS, WORK = 18, 1 << 38                                                # tables of all values: 2^18 rows at once; so many rows times gates for one function, some seconds
LOOK = 1 << 14                                                          # random values, to see at once which functions differ
CASES = 900                                                             # seconds of the processor for all functions of a comparison that are left for the way case by case


def programs(): return subprocess.run([TOOLS + "/yosys", "-V"], capture_output=True, text=True).stdout.strip()[:60] + f" in {TOOLS}"


def libraries(tmp):
    s = [f"{LIB}_{k}_RVT_TT_nldm_211120.lib.gz" for k in ("AO", "OA", "SIMPLE")] + [f"{LIB}_INVBUF_RVT_TT_nldm_220122.lib.gz"]; out = []
    for f in s:
        g = os.path.join(tmp, os.path.basename(f)[:-3]); open(g, "wb").write(subprocess.run(["gunzip", "-c", f], capture_output=True, check=True).stdout); out.append(f"read_liberty -ignore_miss_func -overwrite {g}")
    out.append(f"{BOX}{LIB}_SEQ_RVT_TT_nldm_220123.lib")
    for m in os.environ.get("MACROS", "").split(): out.append(f"{BOX}/macros/{m}/views/{m}_TT.lib")
    if os.path.isdir("/rams"): out += [f"{BOX}/rams/{f}" for f in sorted(os.listdir("/rams")) if f.endswith("_TT.lib")]
    return out


def dots(netlist, out):
    """A module that the synthesis keeps (keep_hierarchy, SYNTH_KEEP_MODULES) is an instance of its own in the first netlist, and Yosys joins the names with a dot when it
    flattens it; OpenROAD has flattened it with a slash (u_ff.meta, u_ff/meta). One form for both, and no two names may become one."""
    t = open(netlist).read(); names = set(re.findall(r"\\\S+", t)); short = {n.replace("/", ".") for n in names}
    if len(short) != len(names): sys.exit(f"{len(names) - len(short)} names in {netlist} differ only in / and .")
    open(out, "w").write(re.sub(r"\\\S+", lambda m: m[0].replace("/", "."), t)); return out


class Refused(Exception):
    """A netlist that is no circuit: it differs from every other one."""


def one_driver(netlist, top, libs, told):
    """Refuses a netlist with a net that has two drivers, and one with more or fewer wires at a bus than the memory or macro has pins. The cells are read here without their functions: with them a tie cell is a constant, Yosys lets a gate
    go that drives against it, and of two tie cells it keeps one; the network that is left looks right, and cec() has nothing to count. Of two clock gates on one net gate() in lec_rtl.py would see one only."""
    steps = [*(re.sub(r"^read_liberty (?!-lib)", "read_liberty -lib ", l) for l in libs), f"read_verilog {netlist}", f"hierarchy -check -top {top}", "setattr -mod -unset keep_hierarchy *", "flatten", f"tee -q -o {told} check"]
    r = subprocess.run([TOOLS + "/yosys", "-q", "-p", "\n".join(steps)], capture_output=True, text=True)
    if r.returncode: sys.exit("yosys: " + (r.stderr or r.stdout)[-800:])
    n = [a or b for a, b in re.findall(r"multiple conflicting drivers for (.*?):?$|(Drivers conflicting with a constant.*)", open(told).read(), re.M)]; wide = re.findall(r"Resizing cell port (\S+ from \d+ bits to \d+ bits)", r.stderr + r.stdout)
    if n: raise Refused(f"{len(n)} nets of the netlist have more than one driver: {' '.join(n)[:200]}")
    if wide: raise Refused(f"{len(wide)} buses of memories or macros have another width than their pins, Yosys fills up with 0: {', '.join(wide)[:200]}")


def refused(why, first, second, report):
    """The report on a netlist that is no circuit."""
    json.dump(dict(first=os.path.basename(first), second=os.path.basename(second), equal=False, difference=why, decided_by="the drivers of every net, counted by yosys (check)", programs=programs(), faults=[]), open(report, "w"), indent=1); print(why, flush=True); sys.exit(1)


def cut(netlist, top, libs, blif):
    netlist = dots(netlist, blif + ".v"); s = blif + ".ys"; one_driver(netlist, top, libs, blif + ".check")
    open(s, "w").write("\n".join([*libs, f"read_verilog {netlist}", f"hierarchy -check -top {top}", "setattr -mod -unset keep_hierarchy *", "flatten", f"dump -o {blif}.boxes c:* t:$* %d", "expose -evert c:* t:$* %d", "aigmap", "opt_clean -purge", f"write_blif {blif}"]) + "\n")
    r = subprocess.run([TOOLS + "/yosys", "-q", s], capture_output=True, text=True)
    if r.returncode: sys.exit("yosys: " + (r.stderr or r.stdout)[-800:])
    open_pins(blif)


def boxes_of(blif):
    """The cells that were cut out: name -> (kind, pins that hang on something)."""
    return {n.lstrip("\\"): (k, set(re.findall(r"^\s*connect \\(\S+) (?!\{ \}$)", c, re.M))) for k, n, c in re.findall(r"^\s*cell \\(\S+) (\S+)\n((?:\s*(?:connect|parameter|attribute) .*\n)*)", open(blif + ".boxes").read(), re.M)} if os.path.exists(blif + ".boxes") else {}


def open_pins(blif):
    """Yosys gives a pin of a register, clock gate or macro that is empty or missing in the netlist a 0, in the circuit it can have any value: it loses its driver here, and cec() does the rest.
    The supply of a macro of ours is an input pin in its Liberty file and stands in no netlist: that it is connected is for the check of the layout (connect.json)."""
    box = boxes_of(blif); loose = {o for o in ends(blif)[1] for g, _, p in [re.sub(r"\[\d+\]$", "", o).rpartition(".")] if g in box and p not in box[g][1] and p not in ("VDD", "VSS")}
    if loose: t = open(blif).read().replace("\\\n", " "); open(blif, "w").write(re.sub(r"^\.names (?:\S+ )*(\S+)\n(?:[01-]* ?1\n)*", lambda m: "" if m[1] in loose else m[0], t, flags=re.M))
    return sorted(loose)


def ends(blif):
    """Names of the inputs and outputs of a blif file."""
    t = open(blif).read().replace("\\\n", " "); return [set(w for l in re.findall(rf"^\.{k}s (.*)$", t, re.M) for w in l.split()) for k in ("input", "output")]


def wire(a, b): return f".names {a} {b}\n1 1\n"


def edit(blif, more=(), gone=(), inputs=(), outputs=()):
    """Another head for a network: pins that go, pins that come, and more logic. The pins stand in the order of their names, so abc may sort them (it does) or not."""
    t = open(blif).read().replace("\\\n", " "); gone = set(gone)
    for k, new in (("inputs", inputs), ("outputs", outputs)):
        old = re.search(rf"^\.{k}(.*)$", t, re.M)[1].split(); t = re.sub(rf"^\.{k}.*$", lambda _: f".{k} " + " ".join(sorted([x for x in old if x not in gone] + list(new))), t, count=1, flags=re.M)
    j = t.rindex(".end"); open(blif, "w").write(t[:j] + "".join(more) + t[j:])


def original(g, known):
    """The gate that g is a copy of, by its name; g itself when it is known."""
    while not known(g):
        if m := COPY.fullmatch(g):
            g = m[1] or m[2] or m[3]
        elif m := SCOPED_COPY.fullmatch(g):
            g = m["source"]
        else:
            break
    return g


def other_kinds(a, b):
    """Registers, clock gates, memories and macros that are another cell in the second network, not only another size of it: with the falling edge, a latch or another memory, the functions at the pins are the same."""
    one, two = ({n: re.sub(r"x[\dpDC]+_ASAP7.*", "", k) for n, (k, _) in boxes_of(f).items()} for f in (a, b))
    r = sorted(f"{n}: {one[o]} -> {k}" for n, k in two.items() if (o := original(n, one.__contains__)) in one and one[o] != k)
    return f"{len(r)} registers, clock gates or macros of another kind: {', '.join(r)[:400]}. " if r else ""


def rings(rows):
    """Nets that stand in a ring of gates without a register, or behind one; rows: inputs and output of every gate."""
    wait = {l[-1]: set(l[:-1]) for l in rows}; users = collections.defaultdict(list); [users[x].append(y) for y, v in wait.items() for x in v]; todo = [x for x in users if x not in wait] + [y for y, v in wait.items() if not v]
    while todo:
        x = todo.pop()
        for y in users.get(x, ()):
            wait[y].discard(x)
            if not wait[y]: todo.append(y)
    return sorted(y for y, v in wait.items() if v)


def copies(a, b, out):
    """split_gates.tcl copies clock gates (<gate>_s1, before: splitgate_<gate>_123), the layout tool does it too (clone_<n>_<gate>), also with registers. A copy is right when every pin of it gets the same
    function as that pin of its original in the first netlist, and then gives the same clock, or from the first write on the same value: ask the first for all pins of the original once more,
    and join the outputs in the second. Returns the files and the numbers of copied clock gates and registers."""
    (ai, ao), (bi, bo) = ends(a), ends(b); cells, of = collections.defaultdict(set), {}
    for n in ao: g, _, p = n.rpartition("."); cells[g].add(p)
    for g in {n.rpartition(".")[0] for n in bo - ao} - {""}:
        o = original(g, cells.__contains__)
        if o != g and o in cells and "" != o: of[g] = o
    # a register that gets something else than its original as long as they hold different values, and has no reset, may never come to hold the same: two counters that woke up different. It is no copy
    if any("ENA" not in cells[o] for o in of.values()):
        front = {l[-1]: l[:-1] for l in rows_of(b)}; own = {f"{g}.{q}" for g, o in of.items() if "ENA" not in cells[o] for q in ("Q", "QN")}
        def behind(*nets):
            seen, stack = set(), list(nets)
            while stack:
                n = stack.pop()
                if n not in seen: seen.add(n); stack += front.get(n, ())
            return seen
        of = {g: o for g, o in of.items() if "ENA" in cells[o] or behind(f"{g}.RESETN", f"{g}.SETN") & bi or not behind(f"{g}.D") & own}
    if not of: return a, b, (0, 0)
    one, two = out + "_a.blif", out + "_b.blif"; shutil.copyfile(a, one); shutil.copyfile(b, two); asked = [(f"{o}.{p}", f"{g}.{p}") for g, o in of.items() for p in cells[o] if f"{g}.{p}" not in ao]
    edit(one, [wire(o, g) for o, g in asked], outputs=[g for o, g in asked]); join = {f"{g}.{q}": f"{o}.{q}" for g, o in of.items() for q in ("GCLK", "Q", "QN") if f"{g}.{q}" in bi}
    edit(two, [wire(o, g) for g, o in join.items()], gone=join, inputs=sorted(set(join.values()) - bi)); n = sum("ENA" in cells[o] for o in of.values()); return one, two, (n, len(of) - n)


def shorted(rows, inputs):
    """Nets with more than one driver: two gates, or a gate and the pin of a register (yosys writes that one as an input which a gate drives as well)."""
    driven = collections.Counter(l[-1] for l in rows); driven.update(inputs); return sorted(x for x, k in driven.items() if k > 1)


def rows_of(blif): return [l.split() for l in re.findall(r"^\.names (.*)$", open(blif).read().replace("\\\n", " "), re.M)]


def idle(a, b, new):
    """Registers and clock gates that only the first netlist has and that nothing reads, no output, no other register and no memory: a module that the synthesis has to keep whole may hold more of them than anybody
    needs, and the layout tool takes out what drives nothing. No value can depend on them, so their pins leave the comparison. One that is read, even by a single function, stays and is a difference. Returns the first network without them (in the file new) and their names."""
    (ai, ao), (_, bo) = ends(a), ends(b); box = boxes_of(a); at = lambda n: re.sub(r"\[\d+\]$", "", n).rpartition(".")[0]; there = {at(n) for n in bo}
    out = {g for g in {at(n) for n in ao - bo} - there if g in box and re.match("DFF|ICG", box[g][0])}
    if not out: return a, []
    front = {l[-1]: l[:-1] for l in rows_of(a)}; pins = collections.defaultdict(list); [pins[at(n)].append(n) for n in ao]
    todo, seen = [n for n in ao if at(n) not in out], set()                            # backwards from all that stays
    while todo:
        n = todo.pop()
        if n in seen: continue
        seen.add(n); todo += front.get(n, ())
        if n in ai and at(n) in out: out.remove(at(n)); todo += pins[at(n)]                  # it is read: it stays, and so does what it reads
    shutil.copyfile(a, new); edit(new, gone={n for n in ai | ao if at(n) in out}); return new, sorted(out)


def cec(a, b, limit=1500, stone=None):
    """Are the two networks the same? (True, "") only when every output is proved to be the same function in both, (False, where), or (None, what is open). All limits are seconds of the processor.
    stone: gives a third network, the first one in another form (stepping()). It helps to find the proof, and is itself never believed."""
    global how, copied, unread
    how = "names and kinds of the cells"; other = other_kinds(a, b); unread, copied = [], (0, 0)
    # a short on the first side, where both drivers stand for the net: whoever reads it reads both, and nothing can be said about it
    if short := shorted(rows_of(a), ends(a)[0]): return None, other + f"{len(short)} nets of the first have more than one driver: {' '.join(short)[:200]}"
    a, unread = idle(a, b, b[:-5] + "_r.blif"); a, b, copied = copies(a, b, b[:-5] + "_c"); (ai, ao), (bi, bo) = ends(a), ends(b)
    # an input that nothing uses may be missing on one side; a missing output is a difference: a register or port without its partner
    if ao != bo: return False, other + f"outputs only in the first: {sorted(ao - bo)[:4]} ({len(ao - bo)}), only in the second: {sorted(bo - ao)[:4]} ({len(bo - ao)})"
    if not ao: return None, "no output on either side: nothing to compare"
    # a net of the second netlist that nothing drives may have any value, for each gate another one, abc takes it for a 0: every use becomes an input of its own, and no function may depend on it. Two drivers on a net are a short
    t = open(b).read().replace("\\\n", " ").replace("\n.names $undef\n", "\n"); rows = [l.split() for l in re.findall(r"^\.names (.*)$", t, re.M)]
    short = shorted(rows, bi); nothing = bo.union(*(l[:-1] for l in rows)) - {l[-1] for l in rows} - bi; loose = []
    if short: return False, other + f"{len(short)} nets of the second have more than one driver: {' '.join(short)[:200]}"
    if ring := rings(rows): return False, other + f"{len(ring)} nets of the second hang on a ring of gates without a register: {' '.join(ring)[:200]}"
    def use(x): loose.append(f"floating:{len(loose)}:{x}"); return loose[-1]
    if nothing: t = re.sub(r"^\.names (.*) (\S+)$", lambda m: f".names {' '.join(use(x) if x in nothing else x for x in m[1].split())} {m[2]}", t, flags=re.M)
    open(b, "w").write(t); edit(b, [wire(use(x), x) for x in sorted(nothing & bo)], inputs=sorted(ai.union(loose) - bi)); edit(a, inputs=sorted(bi.union(loose) - ai))
    hint = other + (f"{len(nothing)} nets of the second have no driver: {' '.join(sorted(nothing))[:200]}. " if nothing else ""); same, why = by_function(a, b, stone=stone)
    if same is None and limit > 0:
        how += ", then cec"; t = solver(f"cec -T {99 * limit} {a} {b}", limit) or ""; same = True if "Networks are equivalent" in t else False if "NOT EQUIVALENT" in t else None          # -T looks at the clock on the wall, now and then: solver() counts the processor's time
        if same is False: why = " ".join(re.sub(r"\s*INPUT:.*", "", l).strip() for l in t.splitlines() if re.match(r"\W*(Networks are NOT|Verification failed|Output )", l))[:600]
    if same is None: how = "nothing, open after " + how
    return (False if other else same), ("" if same and not other else hint + why)


how, copied, unread = "", (0, 0), []                                 # what has decided the last comparison; the clock gates and registers in it that are copies; those of the first netlist that nothing reads and that the second does not have


def copies_on_trust(): return [f"the value of {copied[1]} copied registers, from their reset or first write on"] if copied[1] else []


def solver(commands, seconds):
    """What abc prints; None when it has not come to its end: <seconds> of the processor are over (not of the clock: a busy machine must not leave a function open), it was killed (memory)
    or broke down. After a command that fails abc leaves out the rest and still exits with 0."""
    r = subprocess.run(["prlimit", "--core=0", f"--cpu={seconds}", TOOLS + "/yosys-abc", "-c", commands], capture_output=True, text=True); return None if r.returncode else r.stdout + r.stderr


def sweep(network, m, n):
    """Joins the nodes of a network that a few conflicts prove to be equal, and writes the rest to m: the numbers of the outputs (n in all) that have not become the constant 0. None: no result."""
    if os.path.exists(m): os.remove(m)
    t = solver(f"{network}; strash; &get -n; &st; &fraig -x -C 1000; &write {m}; &cec {m}", 600)            # &cec: what stands in the file is what was to be written (disk full)
    if "Networks are equivalent" not in (t or "") or not os.path.exists(m): return None
    d = open(m, "rb").read().split(b"\n", 1); return [i for i, x in enumerate(d[1].split(b"\n", n)[:n]) if x != b"0"] if d[0].split()[3:5] == [b"0", b"%d" % n] else None


NODE = re.compile(r"^\.names ([^\n]+)\n((?:[01-]* ?1\n)*)", re.M)


def stepping(a, b, c, names, out):
    """One file with the logic of three networks in front of the outputs <names>, over the same inputs, and three outputs for each of them: a = b, a = c, c = b (exclusive or: 0 when equal). The nodes that c shares
    with a and those that it shares with b join the two, even where c itself is wrong. Only the first output of the three, or the other two together, prove a = b. False: a line that this function cannot read."""
    body, inputs = [], set()
    for f, mark in ((a, "a:"), (b, "b:"), (c, "c:")):
        t = open(f).read().replace("\\\n", " "); own = set(re.search(r"^\.inputs(.*)$", t, re.M)[1].split()); inputs |= own; at = {}
        if re.search(r"^(?!\.(model|inputs|outputs|end)\b|#|\s*$)", NODE.sub("", t), re.M): return False
        for m in NODE.finditer(t): *x, y = m[1].split(); at[y] = x, m[2]
        name = lambda n: n if n in own else mark + n; seen, stack = set(), list(names)
        while stack:
            n = stack.pop()
            if n in seen or n not in at: continue
            seen.add(n); x, rows = at[n]; stack += x; body.append(f".names {' '.join(map(name, [*x, n]))}\n{rows}")
        body += [wire(n, mark + n) for n in names if n in own]
    pairs = [(f"?{k:07d}{l}{r}", f"{l}:{n}", f"{r}:{n}") for k, n in enumerate(names) for l, r in ("ab", "ac", "cb")]            # sorted or not, the order is the same
    open(out, "w").write(f".model three\n.inputs {' '.join(sorted(inputs))}\n.outputs {' '.join(p[0] for p in pairs)}\n" + "".join(body) + "".join(f".names {l} {r} {x}\n01 1\n10 1\n" for x, l, r in pairs) + ".end\n"); return True


def network(file):
    """The and-gates of a network that sweep() has let abc write (AIGER) and compare with what it holds: the outputs, and the two inputs of every gate. A signal is twice the number of its node, plus 1 for its inverse; node 0 is the constant 0."""
    d = open(file, "rb").read(); p = d.index(b"\n") + 1; _, i, latches, o, a = map(int, d[:p].split()[1:6]); outs, gates = [], {}
    if latches: raise ValueError(f"{latches} latches in {file}")
    for _ in range(o): q = d.index(b"\n", p); outs.append(int(d[p:q])); p = q + 1
    for n in range(i + 1, i + 1 + a):
        x, two = 2 * n, []
        for _ in range(2):                                                              # each number as the distance to the one before, seven bits in a byte
            shift = 0
            while d[p] > 127: x -= (d[p] & 127) << shift; shift += 7; p += 1
            x -= d[p] << shift; p += 1; two.append(x)
        gates[n] = two
    return outs, gates


def noise(name, bits):
    """Random patterns for a net, the same for the same name: an eighth each with ones in 1 of 2, 4, 16, 64 and 15 of 16, the rest half and half. Rare cases,
    a sum of ten bits that is zero, happen in every group of patterns."""
    r = random.Random(name); k = bits // 8; one = lambda n: functools.reduce(int.__and__, (r.getrandbits(k) for _ in range(n))); v = 0
    for part in (one(1), one(1), one(1), one(1), one(2), one(4), one(6), one(4) ^ ((1 << k) - 1)): v = v << k | part
    return v


def not_zero(net, which):
    """Those of these outputs that are 1 for some random values of the inputs."""
    outs, gates = net; full = (1 << LOOK) - 1; v = collections.defaultdict(lambda: 0); need, todo = set(), [outs[i] >> 1 for i in which]
    while todo:
        n = todo.pop()
        if n in need: continue
        need.add(n); todo += [x >> 1 for x in gates.get(n, ())]
    for n in sorted(need - {0}):
        if n not in gates: v[n] = noise(f"input {n}", LOOK); continue
        x, y = gates[n]; v[n] = (v[x >> 1] ^ full * (x & 1)) & (v[y >> 1] ^ full * (y & 1))
    return [i for i in which if v[outs[i] >> 1] ^ full * (outs[i] & 1)]


def cuts(gates, root, most):
    """Two sets of at most so many signals that stand between the inputs and the rest of the logic in front of root: the one whose size stays the same over most levels, as behind the operands of a product, and the one
    nearest to the inputs. The fewest signals in front of a level are as many as there are paths to it that share no node; one level lower the paths only end earlier, and there may be room for more."""
    level, users, stack, found = {0: 0}, collections.defaultdict(list), [root], []
    while stack:
        n = stack[-1]; two = {x >> 1 for x in gates.get(n, ())}; todo = [x for x in two if x not in level]
        if todo: stack += todo; continue
        stack.pop()
        if n not in level: level[n] = 1 + max(level[x] for x in two) if two else 0; [users[x].append(n) for x in two - {0}]
    inputs = [n for n in level if n and n not in gates]; high = {n: max(level[y] for y in v) for n, v in users.items()}; path = {}         # node on a path -> the one before it, 0 for an input
    for top in range(level[root], 0, -1) if len(level) < 6000 else ():
        path = {n: x for n, x in path.items() if level[n] < top}
        while True:
            came = dict.fromkeys(inputs, 0); todo = list(inputs); end = 0                # n: reached from below, -n: behind it; a node on a path is passed only backwards, which moves that path away
            for u in todo:
                if u > 0: ways = (-u,) if u not in path else (-path[u],) if path[u] else ()
                elif high[-u] >= top: end = u; break
                else: ways = [*users[-u], -u] if -u in path else users[-u]
                for v in ways:
                    if v not in came: came[v] = u; todo.append(v)
            if not end: break
            while end:
                if end > 0:
                    if came[end] == -end: del path[end]
                    else: path[end] = -came[end]
                end = came[end]
        cut = [n for n in came if n > 0 and -n not in came]
        if len(cut) > most: break
        found.append(cut)
    if not found: return []
    size = collections.Counter(map(len, found)).most_common(1)[0][0]; return [next(c for c in found[::-1] if len(c) == size)] + found[-1:] * (len(found[-1]) != size)


def never(gates, signals, budget, most=28, again=2):
    """Are these signals never 1 all together? Tries all values of a few signals in front of them, as if these could have any value; made for products, behind whose 20 to 28 bits solver and diagrams get lost.
    Where they are 1 together all the same, all these rows may need something that never happens, two states at once: that is tried in the same way. True: proved. None: not proved, which says nothing."""
    root, *more = signals; new = max(gates, default=0) + 1; gates = dict(gates)
    for s in more: gates[new] = root, s; root = 2 * new; new += 1
    for few in cuts(gates, root >> 1, most) if root >> 1 in gates else ():
        seen, stack = {0, *few}, [root >> 1]
        while stack:
            n = stack.pop()
            if n not in seen: seen.add(n); stack += [x >> 1 for x in gates[n]]          # an input that is not in the cut: KeyError
        order = sorted(seen - {0, *few}); bit = {n: 1 << j for j, n in enumerate(few)}; on = {0: 0} | bit
        for n in order: x, y = gates[n]; on[n] = on[x >> 1] | on[y >> 1]
        few.sort(key=lambda s: -sum(on[n] & bit[s] > 0 for n in order)); late = few[ROWS:][::-1]; m = len(few) - len(late); full = (1 << (1 << m)) - 1; need, mask, change = None, 0, []
        for s in late: mask |= bit[s]; change.append([n for n in order if on[n] & mask])      # few gates hang on these signals: they change from table to table, and only what hangs on them is calculated again
        if len(order) + sum(len(c) << len(late) - 1 - j for j, c in enumerate(change)) << m > budget[0]: break
        v = {0: 0} | {n: full // ((1 << (1 << j)) + 1) for j, n in enumerate(few[:m])} | dict.fromkeys(late, 0)
        for table in range(1 << len(late)):
            j = (table & -table).bit_length(); v |= {s: full * (table >> k & 1) for k, s in enumerate(late[:j])}; todo = change[j - 1] if table else order; budget[0] -= len(todo) << m
            for n in todo: x, y = gates[n]; a, b = v[x >> 1], v[y >> 1]; v[n] = (full ^ (a | b) if y & 1 else b ^ a & b) if x & 1 else a ^ a & b if y & 1 else a & b
            if one := v[root >> 1] ^ full * (root & 1):
                now = {2 * n for n in few if v[n] & one == one} | {2 * n + 1 for n in few if not v[n] & one}; need = now if need is None else need & now
                if not need: break
        if need is None or need and again and never(gates, sorted(need), budget, most, again - 1): return True
    return None


def by_cases(gates, out, until=float("inf"), most=18):
    """Is the function at signal <out> always 0? One input is set to 0 and to 1 and carried through the gates, the one that leaves the fewest inputs, until there are <most>; then all their patterns are tried at once.
    True: 0 for every pattern. False: a 1 was found. None: the processor time <until> is over."""
    def carry(gates, o, known):
        """The same with the inputs in <known> fixed: the gates that are left, the output, the inputs that are left."""
        kept, twin, need = {}, {}, set(); get = lambda x: known.get(x >> 1, x & ~1) ^ x & 1
        for n in sorted(gates):
            x, y = sorted(map(get, gates[n]))
            if x == 0 or x == y ^ 1: known[n] = 0
            elif x == 1 or x == y: known[n] = y
            elif (x, y) in twin: known[n] = twin[x, y]
            else: twin[x, y] = 2 * n; kept[n] = x, y
        o = get(o); stack = [o >> 1]
        while stack:
            n = stack.pop()
            if n not in need: need.add(n); stack += [x >> 1 for x in kept.get(n, ())]
        return {n: kept[n] for n in need if n in kept}, o, sorted(n for n in need if n and n not in kept)

    todo = [carry(gates, out, {})]
    while todo:
        gates, o, free = todo.pop()
        if time.process_time() > until: return None
        if len(free) > most: todo += min(([carry(gates, o, {n: c}) for c in (0, 1)] for n in free), key=lambda two: len(two[0][2]) + len(two[1][2])); continue
        full = (1 << (1 << len(free))) - 1; v = {0: 0} | {n: full // ((1 << (1 << k)) + 1) for k, n in enumerate(free)}; value = lambda x: v[x >> 1] ^ full * (x & 1)
        for n in sorted(gates): v[n] = value(gates[n][0]) & value(gates[n][1])
        if value(o): return False
    return True


def parity_cut(net, which, path, minimum=64):
    """Expose parity trees on the inputs before proving the rest with ABC.
    Replace their boundary signals by sums of independent parities. Each new
    input stands for a set of original inputs, so a proof for all values
    of the new inputs holds for every original input combination."""
    outs, gates = net
    todo = [outs[i] >> 1 for i in which]
    needed = set()
    while todo:
        n = todo.pop()
        if n in needed: continue
        needed.add(n)
        todo.extend(x >> 1 for x in gates.get(n, ()))
    # Each mask contains the primary inputs of one linear function. Bit 0
    # is its constant term. Inverted edges complement just that bit.
    # Bound this optional step. Fall back to the ordinary proof on bigger cones.
    inputs = needed.difference(gates, {0})
    if len(inputs) < minimum or len(needed) * len(inputs) > 1 << 30: return False
    masks = {n: 1 << i for i, n in enumerate(sorted(inputs), 1)}
    masks[0] = 0
    for n in sorted(needed.intersection(gates)):
        x, y = gates[n]
        if not (x & y & 1) or x >> 1 not in gates or y >> 1 not in gates: continue
        a, b = gates[x >> 1]
        # !(a & b) & !(!a & !b) = a XOR b.
        if sorted((a ^ 1, b ^ 1)) != sorted(gates[y >> 1]): continue
        if a >> 1 in masks and b >> 1 in masks:
            masks[n] = masks[a >> 1] ^ masks[b >> 1] ^ ((a ^ b) & 1)
    todo = [outs[i] >> 1 for i in which]
    seen, body = set(), []
    while todo:
        n = todo.pop()
        if n in seen: continue
        seen.add(n)
        if n in masks: continue
        a, b = gates[n]
        todo.extend([a >> 1, b >> 1])
        body.append(f".names n{a >> 1} n{b >> 1} n{n}\n{1 - (a & 1)}{1 - (b & 1)} 1\n")
    boundary = seen.intersection(masks)
    if not boundary or max((masks[n] >> 1).bit_count() for n in boundary) < minimum: return False
    # A new input i[p] represents the XOR of the set of bits in basis[p].
    # Taking it out of a mask changes neither the represented function nor
    # any other use of these inputs. The highest remaining bit always falls.
    basis = {}
    for n in sorted(boundary, key=lambda j: (masks[j].bit_count(), j)):
        bits = masks[n] & ~1
        value = "one" if masks[n] & 1 else "zero"
        while bits:
            p = bits.bit_length() - 1
            row = basis.setdefault(p, bits)
            if len(body) > 2 * len(needed): return False
            new = f"w{len(body)}"
            body.append(f".names {value} i{p} {new}\n10 1\n01 1\n")
            bits ^= row
            value = new
        body.append(wire(value, f"n{n}"))
    names = [f"o{i:09d}" for i in which]
    for i, name in zip(which,names):
        v = outs[i]
        body.append(f".names n{v >> 1} {name}\n{1 - (v & 1)} 1\n")
    inputs = ' '.join(f'i{p}' for p in basis)
    with open(path, "w") as f:
        f.write(f".model parity\n.inputs {inputs}\n.outputs {' '.join(names)}\n.names zero\n.names one\n1\n")
        f.writelines(body)
        f.write(".end\n")
    return True


def by_function(a, b, seconds=100, stone=None):
    """The same comparison one output at a time, for products, parity and tables, where the solver of "cec" does not come to an end: a sweep with few conflicts per pair
    makes most differences (exclusive or of the two sides) the constant 0; random values show most of the others that are none; each that is left then is tried with all values of a few signals in front of it, becomes a decision diagram, goes to the solver, or is settled case by case.
    Proof in all steps. Of the diagrams and the solver only what abc says itself counts, no file that it writes: one of a diagram may list the zeros of a function instead of its ones, and any can be cut off."""
    global how
    m, m3 = a[:-5] + "_m.aig", a[:-5] + "_m3.aig"; names = sorted(ends(a)[1]); left = sweep(f"miter -m {a} {b}", m, len(names)); how = "sweep"            # abc sorts the names
    if left is None: return None, " no sweep"
    net = network(m) if left and (LOOK or stone) else None
    if seen := not_zero(net, left) if left and LOOK else (): how += ", random values"; return False, f"{len(seen)} functions differ" + (f", {len(left) - len(seen)} not tried" if len(left) > len(seen) else "") + ": " + " ".join(names[i] for i in seen)[:500]
    if left and stone:
        # A different grouping of a wide parity can leave hundreds of
        # outputs open. Use the cut only if ABC proves every one zero.
        cut = m3[:-4] + "_parity.blif"
        if parity_cut(net, left, cut):
            proved = sweep(f"read_blif {cut}", m3, len(left)) == []
            os.remove(cut)
            if proved:
                how += f", {len(left)} functions by a sweep after grouping input parities"
                left = []
    del net
    where = {i: (m, i) for i in left}; third = stone() if left and stone else None
    if third:
        three = m3[:-4] + ".blif"; r = sweep(f"read_blif {three}", m3, 3 * len(left)) if stepping(a, b, third, [names[i] for i in left], three) else None; os.path.exists(three) and os.remove(three)
        if r is not None: r = set(r); where = {i: (m3, 3 * k) for k, i in enumerate(left) if 3 * k in r and {3 * k + 1, 3 * k + 2} & r}; how += f", {len(left) - len(where)} functions with the RTL after alumacc as a stepping stone (proved as well)" * (len(where) < len(left))
    given_up, unlike, until = [], [], time.process_time() + CASES; nets = {f: network(f) for f in {f for f, _ in where.values()}}

    def one(i):
        if max(len(given_up), len(unlike)) >= MANY: return i, (None, "not tried")
        file, k = where[i]; outs, gates = nets[file]
        if never(gates, [outs[k]], [WORK]): return i, (True, "by tables of all values (lec.py)")
        for way, work, limit in (("as decision diagrams", "dc2; dc2; fraig; collapse -B 30000000; muxes; strash; sat", min(seconds, 30)), ("by the solver", "fraig; sat -C 200000", seconds)):
            said = re.findall(r"^(UN)?SATISFIABLE ", solver(f"&read {file}; &cone -O {k} -R 1; &put; {work}", limit) or "", re.M)
            if len(said) == 1: said[0] == "UN" or unlike.append(i); return i, (said[0] == "UN", way)
        if (same := by_cases(gates, outs[k], until)) is not None: same or unlike.append(i); return i, (same, "case by case (lec.py)")
        given_up.append(i); return i, (None, "open")

    with concurrent.futures.ThreadPoolExecutor(int(os.environ.get("NUM_CORES", "1"))) as pool: r = dict(pool.map(one, where))
    [os.remove(f) for f in (m, m3) if os.path.exists(f)]; differ, open_ = ([names[i] for i, x in r.items() if x[0] is v] for v in (False, None)); not_tried = sum(x[1] == "not tried" for x in r.values())
    how += "".join(f", {k} functions {way}" for way, k in sorted(collections.Counter(x[1] for x in r.values()).items()))
    if differ: return False, f"{len(differ)} functions differ" + (f", {not_tried} not tried" if not_tried else "") + ": " + " ".join(differ)[:500]
    return (None, f" open after the sweep, the tables, the decision diagrams, the solver and the cases: {len(open_) - not_tried} of {len(names)}" + (f", {not_tried} more not tried" if not_tried else "") + ": " + " ".join(open_)[:200]) if open_ else (True, "")


def plant(rnd, text, ways=("gate", "gate", "constant", "open", "nets", "clock", "edge", "copy", "driver")):
    """One fault in the netlist text."""
    cells = [m for m in CELL.finditer(text) if m[1] not in ("module", "endmodule", "assign", "wire", "input", "output")]; gates = [m for m in cells if "ASAP7" in m[1] and not SEQ.match(m[1]) and not re.match(r"(TIE|FILL|TAP|DECAP)", m[1])]
    flops = [m for m in cells if SEQ.match(m[1]) and ".CLK" in m[3]]; clocks = sorted({p[1] for m in flops for p in PIN.findall(m[3]) if p[0] == "CLK"}); kind = lambda m: (re.match(r"([A-Z0-9]+?)x", m[1]) or [0, ""])[1]
    twins = TWINS if any(kind(m) in TWINS for m in gates) else {"BUF": "INV", "INV": "BUF"}                                                                # a block of nothing but wires has repeaters only
    known = {m[2].lstrip("\\"): m for m in cells if m[1].startswith("ICG")}; copied = [m for n, m in known.items() if (o := original(n, lambda g: g != n and g in known)) in known and o != n]; rising = [m for m in flops if m[1].startswith("DFFHQ")]
    pin = lambda m, name: re.search(rf"\.{name}\s*\(\s*([^()]*?)\s*\)", m[3]); enables = sorted({pin(m, "ENA")[1] for m in known.values() if pin(m, "ENA")}); swap = lambda m, p, new: text[:m.start(3) + p.start(1)] + new + " " + text[m.start(3) + p.end(1):]
    pins = [(m, p) for m in rnd.sample(gates, min(200, len(gates))) for p in PIN.finditer(m[3]) if p[1] not in ("Y", "CON", "SN", "H", "L")]; able = dict(gate=any(kind(m) in twins for m in gates), constant=pins, open=pins, nets=len({p[2] for m, p in pins}) > 1, clock=len(clocks) > 1, edge=rising, copy=copied and len(enables) > 1, driver=gates)
    choices = [w for w in ways if able[w]]
    if not choices and not gates:
        # A hierarchy made entirely of hard macros has no gate to mutate.
        # A direct connection to a scalar primary input is a known load.
        # Keep output pins, supply nets and vector expressions intact.
        inputs = set(re.findall(r"^\s*input\s+(?:wire\s+)?([a-zA-Z_]\w*)\s*;", text, re.M))
        pins = [(m, p) for m in cells for p in PIN.finditer(m[3]) if p[2] in inputs and p[2].upper() not in {"VDD", "VSS", "VCC", "GND"}]
        able.update(constant=pins, open=pins, nets=len({p[2] for m, p in pins}) > 1)
        choices = [w for w in ways if able[w]]
    if not choices:
        raise ValueError("No eligible pin or cell for the requested netlist fault")
    what = rnd.choice(choices)
    if what == "gate":
        m = rnd.choice([m for m in gates if kind(m) in twins]); k = kind(m); new = f"{twins[k]}x1_ASAP7_75t_R"
        if new[:-12] not in KINDS: new = next(n for n in KINDS_FULL if n.startswith(twins[k] + "x") and n.endswith("_R"))
        return what, f"{m[2]} {m[1]} -> {new}", text[:m.start(1)] + new + text[m.end(1):]
    if what == "driver":                                                               # a second one on the net of a gate: an inverter behind one of its inputs, or a tie cell
        m, p, q = next((m, p, q) for m in rnd.sample(gates, len(gates)) if (p := re.search(r"\.(?:Y|CON|SN)\s*\(\s*([^()\s][^()]*?)\s*\)", m[3])) and (q := next((x for x in PIN.finditer(m[3]) if x[1] not in ("Y", "CON", "SN") and x[2].strip()), None)))
        new = rnd.choice((f"INVx1_ASAP7_75t_R second_driver (.A({q[2]} ), .Y({p[1]} ));", f"TIELOx1_ASAP7_75t_R second_driver (.L({p[1]} ));", f"TIEHIx1_ASAP7_75t_R second_driver (.H({p[1]} ));")); return what, f"{p[1]}, the net of {m[2]}: {new.split()[0]}", text[:m.end()] + "\n  " + new + "\n" + text[m.end():]
    if what == "clock": m = rnd.choice(flops); p = pin(m, "CLK"); other = rnd.choice([c for c in clocks if c != p[1]]); return what, f"{m[2]} CLK {p[1]} -> {other}", swap(m, p, other)
    if what == "copy": m = rnd.choice(copied); p = pin(m, "ENA"); other = rnd.choice([e for e in enables if e != p[1]]); return what, f"{m[2]} ENA {p[1]} -> {other}", swap(m, p, other)
    if what == "edge": m = rnd.choice(rising); new = m[1].replace("DFFHQ", "DFFLQ"); return what, f"{m[2]} {m[1]} -> {new}", text[:m.start(1)] + new + text[m.end(1):]
    if what == "nets":
        m, p = rnd.choice(pins); n, q = rnd.choice([(n, q) for n, q in pins if q[2] != p[2]])
        one, two = sorted(((m.start(3) + p.start(2), m.start(3) + p.end(2), q[2]), (n.start(3) + q.start(2), n.start(3) + q.end(2), p[2]))); return what, f"{m[2]}.{p[1]} <-> {n[2]}.{q[1]}", text[:one[0]] + one[2] + " " + text[one[1]:two[0]] + two[2] + " " + text[two[1]:]
    m, p = rnd.choice(pins); c = "" if what == "open" else rnd.choice(("1'b0", "1'b1")); a = m.start(3) + p.start(2); return what, f"{m[2]}.{p[1]} " + (f"= {c}" if c else "hangs on nothing"), text[:a] + c + text[m.start(3) + p.end(2):]


def faults_in(text, n, seed, libs, res, report, compare):
    """n planted faults, one after another; compare: the netlist's text -> the answer of cec()."""
    global KINDS, KINDS_FULL
    rnd = random.Random(int(seed)); KINDS_FULL = sorted(set(re.findall(r"cell\s*\(\"?(\w+)\"?\)", "".join(open(l.split()[-1]).read() for l in libs[:4])))); KINDS = {k[:-12] for k in KINDS_FULL if k.endswith("_ASAP7_75t_R")}
    for k in range(int(n) if CELL.search(text) else 0):
        what, where, bad = plant(rnd, text)
        try: s, w = compare(bad)
        except Refused as e: s, w = False, str(e)
        except SystemExit as e: s, w = None, str(e)                                      # yosys refuses the netlist
        res["faults"].append(dict(fault=what, where=where, found=s is False, neutral=s is True, note=w)); print(k, what, where, "found" if s is False else "NEUTRAL" if s else "undecided", w[:120], flush=True); json.dump(res, open(report, "w"), indent=1)


def main(first, second, top, report, faults=os.environ.get("LEC_FAULTS", "2"), seed="1"):
    t0 = time.time(); tmp = tempfile.mkdtemp(); libs = libraries(tmp); a, b = f"{tmp}/a.blif", f"{tmp}/b.blif"; text = open(second).read()
    for name, f, blif in (("first", first, a), ("second", second, b)):
        try: cut(f, top, libs, blif)
        except Refused as e: refused(f"{name} netlist: {e}", first, second, report)
    kinds = [collections.Counter(re.sub(r"x[\dpDC]+_ASAP7.*", "", m[1]) for m in CELL.finditer(open(f).read()) if m[1] not in ("module", "assign")) for f in (first, second)]
    i, o = ends(b); same, why = cec(a, b); n, left = copied, unread
    res = dict(copied_clock_gates=n[0], copied_registers=n[1], only_in_the_first_and_read_by_nothing=dict(number=len(left), names=left[:6]), first=os.path.basename(first), second=os.path.basename(second), equal=same, difference=why, decided_by=f"{how}; on trust: {', '.join(TRUST + copies_on_trust())}", programs=programs(), compared_functions=len(o), free_inputs=len(i),
        gates=[sum(v for k, v in c.items() if not SEQ.match(k)) for c in kinds], registers_and_clock_gates=[sum(v for k, v in c.items() if SEQ.match(k)) for c in kinds], seconds=round(time.time() - t0), memory_mb=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss >> 10, faults=[])
    json.dump(res, open(report, "w"), indent=1); print(json.dumps(res)[:900], flush=True)

    def compare(bad): f = f"{tmp}/bad.v"; open(f, "w").write(bad); cut(f, top, libs, f"{tmp}/bad.blif"); return cec(a, f"{tmp}/bad.blif")
    faults_in(text, faults, seed, libs, res, report, compare); res["seconds"] = round(time.time() - t0); json.dump(res, open(report, "w"), indent=1); sys.exit(0 if same else 1)


if __name__ == "__main__":
    main(*sys.argv[1:])
