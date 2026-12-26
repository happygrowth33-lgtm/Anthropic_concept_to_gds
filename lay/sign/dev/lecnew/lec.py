#!/usr/bin/env python3
"""Formal comparison of two netlists of one block, for all inputs and all states: what the synthesis wrote against what the layout ended with
(sizes, buffers, clock tree, repairs of timing and routing lie between them).

  lec.py <first.v> <second.v> <top> <report.json> [planted faults] [seed]      in the container of OpenROAD-flow-scripts
Every flip-flop, clock gate, memory and hard macro is cut out: what it gives is an input of the comparison, what it gets is an output, under
the same names in both. In between every output must be the same function (abc cec: proof, not random patterns). The clock pins too: each
flip-flop must hang on the same clock gate in both. Libraries: functions of the kit's gates; /rams and /macros only as black boxes.
Planted faults: in copies of the second netlist one gate becomes another one, one pin gets a constant, two nets change places or a clock pin
goes to another clock; every one must be found. "neutral": abc proves the copy equal to the first netlist, so the function did not change."""
import collections
import json
import os
import random
import re
import resource
import subprocess
import sys
import tempfile
import time

TOOLS = "/OpenROAD-flow-scripts/tools/install/yosys/bin"; LIB = "/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t"
CELL = re.compile(r"^\s*(\w+)\s+(\\\S+|\w+)\s*\(\s*(\..*?)\)\s*;", re.S | re.M); PIN = re.compile(r"\.(\w+)\s*\(\s*([^()]*?)\s*\)")
SAME = os.path.join(os.path.dirname(os.path.abspath(__file__)), "same")
SEQ = re.compile(r"^(DFF|DLL|DHL|DLH|ICG|SDF)"); BOX = "read_liberty -lib -ignore_miss_func -overwrite "
TWINS = {"NAND2": "NOR2", "NOR2": "NAND2", "AND2": "OR2", "OR2": "AND2", "XOR2": "XNOR2", "XNOR2": "XOR2", "NAND3": "NOR3", "NOR3": "NAND3", "AND3": "OR3", "OR3": "AND3", "AOI21": "OAI21", "OAI21": "AOI21", "AO21": "OA21", "OA21": "AO21", "AOI22": "OAI22", "OAI22": "AOI22", "AO22": "OA22", "OA22": "AO22"}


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


def cut(netlist, top, libs, blif):
    netlist = dots(netlist, blif + ".v"); s = blif + ".ys"; open(s, "w").write("\n".join([*libs, f"read_verilog {netlist}", f"hierarchy -check -top {top}", "setattr -mod -unset keep_hierarchy *", "flatten", "expose -evert c:* t:$* %d", "aigmap", "opt_clean -purge", f"write_blif {blif}"]) + "\n")
    r = subprocess.run([TOOLS + "/yosys", "-q", s], capture_output=True, text=True)
    if r.returncode: sys.exit("yosys: " + (r.stderr or r.stdout)[-800:])


def ends(blif):
    """Names of the inputs and outputs of a blif file."""
    t = open(blif).read().replace("\\\n", " "); return [set(w for l in re.findall(rf"^\.{k}s (.*)$", t, re.M) for w in l.split()) for k in ("input", "output")]


def copies(a, b, out):
    """split_gates.tcl copies clock gates (<gate>_s1, before: splitgate_<gate>_123). A copy is right when it gets the same functions as its original
    in the first netlist, and then gives the same clock: ask the first for the original's pins once more, and join the outputs in the second."""
    (ai, ao), (bi, bo) = ends(a), ends(b); more = collections.defaultdict(dict)
    for n in bo - ao:
        g, _, p = n.rpartition("."); o = g
        while f"{o}.{p}" not in ao and (m := re.fullmatch(r"splitgate_(.+)_\d+|(.+)_s\d+", o)): o = m[1] or m[2]      # a copy of a copy as well
        if o != g and f"{o}.{p}" in ao: more[g][p] = o
    if not more: return a, b, 0
    ta, tb = open(a).read(), open(b).read(); i = ta.index("\n.outputs") + 9; j = ta.rindex(".end")
    ta = ta[:i] + "".join(f" {g}.{p}" for g, v in more.items() for p in v) + ta[i:j] + "".join(f".names {o}.{p} {g}.{p}\n1 1\n" for g, v in more.items() for p, o in v.items()) + ta[j:]
    k = tb.index("\n.outputs"); head = tb[:k]; gates = {g: next(iter(v.values())) for g, v in more.items()}; tail = ""
    for g, o in gates.items():
        q = f"{g}.GCLK"
        if q in bi: head = re.sub(rf"(?<=\s){re.escape(q)}(?=\s|$)", "", head, count=1); tail += f".names {o}.GCLK {q}\n1 1\n"
    if any(f"{o}.GCLK" not in bi for o in gates.values()): head += " \\\n" + " ".join(sorted({f"{o}.GCLK" for o in gates.values() if f"{o}.GCLK" not in bi}))
    j = tb.rindex(".end"); open(out + "_a.blif", "w").write(ta); open(out + "_b.blif", "w").write(head + tb[k:j] + tail + tb[j:]); return out + "_a.blif", out + "_b.blif", len(gates)


def cec(a, b, limit=int(os.environ.get("LEC_LIMIT", "900"))):
    a, b, n = copies(a, b, b[:-5] + "_c"); (ai, ao), (bi, bo) = ends(a), ends(b)
    # an input that nothing uses may be missing on one side; a missing output is a difference: a register or port without its partner
    if ao != bo: return False, f"outputs only in the first: {sorted(ao - bo)[:4]} ({len(ao - bo)}), only in the second: {sorted(bo - ao)[:4]} ({len(bo - ao)})"
    for f, more in ((a, bi - ai), (b, ai - bi)):
        if more: t = open(f).read(); i = t.index("\n.outputs"); open(f, "w").write(t[:i] + " \\\n" + " ".join(sorted(more)) + t[i:])
    left, of = [], len(ao)
    if os.path.exists(SAME):                                          # first an engine that is good at exclusive ors (same.cpp); what it leaves open goes to abc
        s = f"{b[:-5]}_s"; subprocess.run([SAME, a, b, s + ".txt", "400", "4", s + "_a.blif", s + "_b.blif"], stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL); w = [l.split() for l in open(s + ".txt")] if os.path.exists(s + ".txt") else []
        if w and w[-1][0] == "same":                                  # its last line: it has come to its end
            if bad := [x for x in w if x[0] == "differ"]: return False, f"{len(bad)} of {of} functions differ, first {bad[0][1]} ({' '.join(bad[0][2:12])})"
            left = [x[1] for x in w if x[0] == "open"]
            if not left: return True, ""
            a, b = s + "_a.blif", s + "_b.blif"
    r = subprocess.run([TOOLS + "/yosys-abc", "-c", f"cec -T {limit} {a} {b}"], capture_output=True, text=True, preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CPU, (limit + 120, limit + 180))); t = r.stdout + r.stderr      # -T alone does not hold it
    if "Networks are equivalent" in t: return True, ""
    if "NOT EQUIVALENT" in t: return False, " ".join(re.sub(r"\s*INPUT:.*", "", l).strip() for l in t.splitlines() if re.match(r"\W*(Networks are NOT|Verification failed|Output )", l))[:600]
    return None, f"{len(left) or of} of {of} functions open after {limit} processor seconds of abc: {' '.join(left[:6])} {'' if left else t[-300:]}"


def plant(rnd, text):
    """One fault in the netlist text."""
    cells = [m for m in CELL.finditer(text) if m[1] not in ("module", "endmodule", "assign", "wire", "input", "output")]; gates = [m for m in cells if "ASAP7" in m[1] and not SEQ.match(m[1]) and not re.match(r"(TIE|FILL|TAP|DECAP)", m[1])]
    flops = [m for m in cells if SEQ.match(m[1]) and ".CLK" in m[3]]; clocks = sorted({p[1] for m in flops for p in PIN.findall(m[3]) if p[0] == "CLK"})
    what = rnd.choice(["gate", "gate", "constant", "nets"] + (["clock"] if len(clocks) > 1 else []))
    if what == "gate":
        m = rnd.choice([m for m in gates if re.match(r"([A-Z0-9]+?)x", m[1]) and re.match(r"([A-Z0-9]+?)x", m[1])[1] in TWINS]); k = re.match(r"([A-Z0-9]+?)x", m[1])[1]; new = f"{TWINS[k]}x1_ASAP7_75t_R"
        if new[:-12] not in KINDS: new = next(n for n in KINDS_FULL if n.startswith(TWINS[k] + "x") and n.endswith("_R"))
        return what, f"{m[2]} {m[1]} -> {new}", text[:m.start(1)] + new + text[m.end(1):]
    if what == "clock":
        m = rnd.choice(flops); p = re.search(r"\.CLK\s*\(\s*([^()]*?)\s*\)", m[3]); other = rnd.choice([c for c in clocks if c != p[1]]); a = m.start(3) + p.start(1); return what, f"{m[2]} CLK {p[1]} -> {other}", text[:a] + other + " " + text[m.start(3) + p.end(1):]
    pins = [(m, p) for m in rnd.sample(gates, min(200, len(gates))) for p in PIN.finditer(m[3]) if p[1] not in ("Y", "CON", "SN", "H", "L")]; (m, p), (n, q) = rnd.sample(pins, 2)
    if what == "nets" and p[2] != q[2]:
        one, two = sorted(((m.start(3) + p.start(2), m.start(3) + p.end(2), q[2]), (n.start(3) + q.start(2), n.start(3) + q.end(2), p[2]))); return what, f"{m[2]}.{p[1]} <-> {n[2]}.{q[1]}", text[:one[0]] + one[2] + " " + text[one[1]:two[0]] + two[2] + " " + text[two[1]:]
    c = rnd.choice(("1'b0", "1'b1")); a = m.start(3) + p.start(2); return "constant", f"{m[2]}.{p[1]} = {c}", text[:a] + c + text[m.start(3) + p.end(2):]


def main(first, second, top, report, faults=os.environ.get("LEC_FAULTS", "2"), seed="1"):
    global KINDS, KINDS_FULL
    t0 = time.time(); tmp = tempfile.mkdtemp(); libs = libraries(tmp); a, b = f"{tmp}/a.blif", f"{tmp}/b.blif"; cut(first, top, libs, a); cut(second, top, libs, b); text = open(second).read()
    kinds = [collections.Counter(re.sub(r"x[\dpDC]+_ASAP7.*", "", m[1]) for m in CELL.finditer(open(f).read()) if m[1] not in ("module", "assign")) for f in (first, second)]
    same, why = cec(a, b); i, o = ends(b); res = dict(copied_clock_gates=copies(a, b, f"{tmp}/n")[2], first=os.path.basename(first), second=os.path.basename(second), equal=same, difference=why, compared_functions=len(o), free_inputs=len(i),
        gates=[sum(v for k, v in c.items() if not SEQ.match(k)) for c in kinds], registers_and_clock_gates=[sum(v for k, v in c.items() if SEQ.match(k)) for c in kinds], seconds=round(time.time() - t0), memory_mb=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss >> 10, faults=[])
    json.dump(res, open(report, "w"), indent=1); print(json.dumps(res)[:900], flush=True); rnd = random.Random(int(seed)); KINDS_FULL = sorted(set(re.findall(r"cell\s*\(\"?(\w+)\"?\)", "".join(open(l.split()[-1]).read() for l in libs[:4])))); KINDS = {k[:-12] for k in KINDS_FULL if k.endswith("_ASAP7_75t_R")}
    for k in range(int(faults)):
        what, where, bad = plant(rnd, text); f = f"{tmp}/bad.v"; open(f, "w").write(bad); cut(f, top, libs, f"{tmp}/bad.blif"); s, w = cec(a, f"{tmp}/bad.blif")
        res["faults"].append(dict(fault=what, where=where, found=s is False, neutral=s is True, note=w)); print(k, what, where, "found" if s is False else "NEUTRAL" if s else "undecided", w[:120], flush=True); json.dump(res, open(report, "w"), indent=1)
    res["seconds"] = round(time.time() - t0); json.dump(res, open(report, "w"), indent=1); sys.exit(0 if same else 1)


if __name__ == "__main__":
    main(*sys.argv[1:])
