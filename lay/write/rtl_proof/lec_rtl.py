#!/usr/bin/env python3
"""Formal comparison of the RTL of a block with its netlist from the synthesis, for all inputs and all states. With lec.py (synthesis = finished
netlist) and connect.py (finished netlist = layout) the chain from the source text to the shapes is closed.

  lec_rtl.py <1_1_yosys_canonicalize.rtlil> <1_2_yosys.v> <top> <report.json> [planted faults] [seed]     in the container of OpenROAD-flow-scripts
First file: the RTL as it was read (SystemVerilog front end slang), before any optimisation. Each flip-flop has the name of its signal in both, "due[10]"
and "due[10]$_DFF_PN0_". All flip-flops, memories and hard macros are cut out; every pin of them and of the block must be the same function of the
others (abc cec: proof). An enable is compared as "D or the old value": in the RTL a multiplexer, in the netlist the enable of the clock gate in front.
Trusted, not proved: the front end, and the removal of flip-flops that never change, that nobody reads or that are the same as another one
(the same passes of Yosys run on the RTL here): "removed" counts those that only one side still has, and must be empty."""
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

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lec          # noqa: E402

FF = "(* blackbox *) module FF (input C, D, S, R, output Q); endmodule\n"
# what Yosys makes out of the RTL; the clock edge goes into the comparison as the sign of C
MAP = "".join(f"module \\$_DFF_{p}_ (input C, D, output Q); FF \\_TECHMAP_REPLACE_._.ff (.C({c}C), .D(D), .S(1'b1), .R(1'b1), .Q(Q)); endmodule\n"
              f"module \\$_DFF_{p}N0_ (input C, D, R, output Q); FF \\_TECHMAP_REPLACE_._.ff (.C({c}C), .D(D), .S(1'b1), .R(R), .Q(Q)); endmodule\n"
              f"module \\$_DFF_{p}N1_ (input C, D, R, output Q); FF \\_TECHMAP_REPLACE_._.ff (.C({c}C), .D(D), .S(R), .R(1'b1), .Q(Q)); endmodule\n"
              f"module \\$_DFF_{p}P0_ (input C, D, R, output Q); FF \\_TECHMAP_REPLACE_._.ff (.C({c}C), .D(D), .S(1'b1), .R(~R), .Q(Q)); endmodule\n"
              f"module \\$_DFF_{p}P1_ (input C, D, R, output Q); FF \\_TECHMAP_REPLACE_._.ff (.C({c}C), .D(D), .S(~R), .R(1'b1), .Q(Q)); endmodule\n"
              f"module \\$_ALDFF_{p}N_ (input C, L, D, AD, output Q); FF \\_TECHMAP_REPLACE_._.ff (.C({c}C), .D(D), .S(L | ~AD), .R(L | AD), .Q(Q)); endmodule\n" for p, c in (("P", ""), ("N", "~")))
# the kit's flip-flops with one more pin, the enable of the clock gate that stood in front
KIT = "".join(f"module DFF{e}Q{n}x{k}_ASAP7_75t_R (input CLK, D, E, output Q{n}); wire q; FF ff (.C({c}CLK), .D(E ? D : q), .S(1'b1), .R(1'b1), .Q(q)); assign Q{n} = {'~' if n else ''}q; endmodule\n"
              for e, c in (("H", ""), ("L", "~")) for n, ks in (("N", (1, 2, 3)), ("", (4,))) for k in ks) + \
      "module DFFASRHQNx1_ASAP7_75t_R (input CLK, D, E, RESETN, SETN, output QN); wire q; FF ff (.C(CLK), .D(E ? D : q), .S(SETN), .R(RESETN), .Q(q)); assign QN = ~q; endmodule\n"
OPT = "\n".join(["opt_expr", "opt_merge", "opt_muxtree", "opt_reduce", "opt_dff", "opt_clean"] * 4)


def yosys(tmp, name, text):
    s = f"{tmp}/{name}.ys"; open(s, "w").write(text + "\n"); r = subprocess.run([lec.TOOLS + "/yosys", "-q", s], capture_output=True, text=True)
    if r.returncode: sys.exit(f"yosys {name}: " + (r.stderr or r.stdout)[-1500:])


def cut(top, boxes, blif): return f"select {top}\nexpose -evert t:FF {' '.join('t:' + b for b in boxes)}\nselect -clear\nbmuxmap\ndemuxmap\ntechmap\nsetundef -zero\naigmap\nopt_clean -purge\nwrite_blif {blif}"


def gold(rtlil, top, boxes, tmp):
    """The RTL with every flip-flop as a cut; names: every name that a flip-flop's output has -> name of the cell."""
    open(f"{tmp}/ff.v", "w").write(FF); open(f"{tmp}/map.v", "w").write(MAP)
    yosys(tmp, "gold", f"""read_rtlil {rtlil}
hierarchy -check -top {top}
proc
setattr -mod -unset keep_hierarchy *
flatten
tribuf -logic
opt_expr; opt_clean
opt -nodffe -nosdff
fsm
opt
memory -nomap
opt_clean
memory_map
{OPT}
techmap t:$pmux
bmuxmap
demuxmap
simplemap t:$mux t:$bwmux t:$dff t:$adff t:$aldff t:$dffe t:$adffe t:$aldffe t:$sdff t:$sdffe t:$sdffce
{OPT}
opt_dff -sat
opt_expr; opt_clean
dffunmap
opt_expr
rename -wire -move-to-cell t:$_*DFF*
read_verilog {tmp}/ff.v
techmap -map {tmp}/map.v t:$_*DFF*
select -assert-none {top}/t:$_*DFF* {top}/t:$*latch* {top}/t:$*dff*
write_json {tmp}/gold.json
{cut(top, boxes, tmp + '/gold.blif')}""")
    m = json.load(open(f"{tmp}/gold.json"))["modules"][top]; of, names = collections.defaultdict(list), {}
    for n, w in m["netnames"].items():
        for i, b in enumerate(w["bits"]):
            k = w.get("offset", 0) + (len(w["bits"]) - 1 - i if w.get("upto") else i); of[b].append(f"{n}[{k}]" if len(w["bits"]) > 1 or w.get("offset") else n)
    cells = [n.removesuffix("._.ff") for n, c in m["cells"].items() if c["type"] == "FF"]
    for n in cells:
        for a in of[m["cells"][n + "._.ff"]["connections"]["Q"][0]] + [n]: names[a] = n
    return names, set(cells)


def gate(netlist, top, boxes, libs, names, tmp, blif, faults=None):
    """The netlist: flip-flops under the names of the RTL, the clock gates in front of them as enables."""
    yosys(tmp, "flat", "\n".join([*libs, f"read_verilog {netlist}", f"hierarchy -check -top {top}", "setattr -mod -unset keep_hierarchy *", "flatten", f"write_verilog -noattr {tmp}/flat.v"]))
    text = open(f"{tmp}/flat.v").read(); gates = {}; found = []
    for m in lec.CELL.finditer(text):
        if m[1].startswith("ICG"): p = dict(lec.PIN.findall(m[3])); gates[p["GCLK"].strip()] = (p["CLK"].strip(), p["ENA"].strip(), p.get("SE", "1'b0").strip())
    seen, lost, out, at, used = {}, [], [], 0, set()

    def clock(c):
        """The clock behind all gates and the enables on the way."""
        en = []
        while c in gates: used.add(c); c, e, s = gates[c]; en.append(e if s == "1'h0" or s == "1'b0" else f"({e} | {s})")
        return c, " & ".join(en) or "1'b1"
    for m in lec.CELL.finditer(text):
        if m[1].startswith("ICG"): continue
        if not re.match(r"DFF", m[1]): continue
        n = re.sub(r"\$_[A-Z]+_[PN01]+_$", "", m[2].lstrip("\\")).replace("/", "."); g = names.get(n)
        if g is None or g in seen: lost.append(n); g = n + ".unknown"
        seen[g] = n; pins = dict(lec.PIN.findall(m[3])); c, e = clock(pins["CLK"].strip()); pins["CLK"] = c + " "; out += [text[at:m.start()], f"  {m[1]} \\{g}._ ({', '.join(f'.{k}({v} )' for k, v in pins.items())}, .E({e} ));\n"]; at = m.end()
    open(f"{tmp}/net.v", "w").write("".join(out) + text[at:]); open(f"{tmp}/kit.v", "w").write(FF + KIT)
    logic = [l for l in libs if "SEQ" not in l]; icg = [l for l in libs if "SEQ" in l]            # a clock gate that is left (in the RTL itself) stays a black box
    yosys(tmp, "gate", "\n".join([*logic, *icg, f"delete DFF*", f"read_verilog -overwrite {tmp}/kit.v", f"read_verilog {tmp}/net.v", f"hierarchy -check -top {top}", "flatten", "opt_clean", cut(top, boxes, blif)]))
    return seen, lost, len(gates), len(used)


def main(rtlil, netlist, top, report, faults=os.environ.get("LEC_FAULTS", "2"), seed="1"):
    t0 = time.time(); tmp = os.environ.get("KEEP_TMP") or tempfile.mkdtemp(); libs = lec.libraries(tmp); boxes = sorted(set(re.findall(r"^\s*(ram2p_\w+|%s)\s" % "|".join(os.environ.get("MACROS", "").split() or ["no_macros"]), open(netlist).read(), re.M)))
    names, cells = gold(rtlil, top, boxes, tmp); print(f"{time.time() - t0:.0f} s  RTL: {len(cells)} flip-flops, black boxes {boxes}", flush=True)
    seen, lost, gates, used = gate(netlist, top, boxes, libs, names, tmp, f"{tmp}/gate.blif"); missing = sorted(cells - set(seen))
    print(f"{time.time() - t0:.0f} s  netlist: {len(seen)} flip-flops, {len(lost)} not in the RTL {lost[:6]}, {len(missing)} only in the RTL {missing[:6]}; {used} of {gates} clock gates resolved", flush=True)
    # flip-flops that the synthesis has dropped: their own pins are not compared, but their outputs stay free inputs of the RTL. Equal then proves that nothing depends on them.
    pins = {f"{m}._.ff.{p}" for m in missing for p in "CDSR"}; g = open(f"{tmp}/gold.blif").read().replace("\\\n", " ")
    open(f"{tmp}/gold.blif", "w").write(re.sub(r"^\.outputs (.*)$", lambda m: ".outputs " + " ".join(w for w in m[1].split() if w not in pins), g, flags=re.M))
    same, why = lec.cec(f"{tmp}/gold.blif", f"{tmp}/gate.blif"); i, o = lec.ends(f"{tmp}/gate.blif")
    res = dict(rtl=os.path.basename(rtlil), netlist=os.path.basename(netlist), equal=same, difference=why, compared_functions=len(o), free_inputs=len(i), registers=len(seen), clock_gates=gates, only_in_the_netlist=lost[:50], only_in_the_rtl=missing[:50],
               removed=[len(lost), len(missing)], seconds=round(time.time() - t0), memory_mb=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024, faults=[])
    json.dump(res, open(report, "w"), indent=1); print(json.dumps(res)[:1200], flush=True); rnd = random.Random(int(seed)); text = open(netlist).read()
    lec.KINDS_FULL = sorted(set(re.findall(r"cell\s*\(\"?(\w+)\"?\)", "".join(open(l.split()[-1]).read() for l in libs[:4])))); lec.KINDS = {k[:-12] for k in lec.KINDS_FULL if k.endswith("_ASAP7_75t_R")}
    for k in range(int(faults) if same else 0):
        what, where, bad = lec.plant(rnd, text); f = f"{tmp}/bad.v"; open(f, "w").write(bad); gate(f, top, boxes, libs, names, tmp, f"{tmp}/bad.blif"); s, w = lec.cec(f"{tmp}/gold.blif", f"{tmp}/bad.blif")
        res["faults"].append(dict(fault=what, where=where, found=s is False, neutral=s is True, note=w)); print(k, what, where, "found" if s is False else "NEUTRAL" if s else "undecided", w[:120], flush=True); json.dump(res, open(report, "w"), indent=1)
    res["seconds"] = round(time.time() - t0); json.dump(res, open(report, "w"), indent=1); sys.exit(0 if same else 1)


if __name__ == "__main__":
    main(*sys.argv[1:])
