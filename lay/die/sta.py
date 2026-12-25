#!/usr/bin/env python3
"""Timing between the parts of the die -> out/sta/: netlist, wires and constraints for OpenROAD's timing engine, then sta.tcl per corner.

  sta.sh                      TT, SS, FF; table in out/sta/table.txt
  EARLY=1 sta.sh              macros without a finished layout take part with their models after the clock tree (early.sh), wires estimated

The netlist is the one that check.py compares with the geometry (out/net/net.json.gz); of the die it takes the always-on part, the four
bands of the right side, their eight strips, and the registers on the way to the core dies below the first strip. The left side is its
mirror image. The parts are the Liberty models of their layouts at the corner; what has no layout yet is cut off, its pins become ports.
Wires exist only in the fields between band, strip and registers (jog.py): 8.64 um down and the way sideways. Everything else touches.
"""
import collections
import gzip
import json
import os
import re
import geo
import parts

OUT = geo.LAY / "die/out"; W = OUT / "sta"; W.mkdir(parents=True, exist_ok=True)
CELL = json.load(gzip.open(OUT / "net/net.json.gz"))["modules"]["hbf_base_die"]["cells"]
MAC = {n: parts.load(n) for n in parts.SIZE}
EARLY = OUT / "early"


def models(n, p):
    """{corner: Liberty file}, LEF file of a macro; None without a layout"""
    block = n.removesuffix("_0").removesuffix("_1")
    f = {c: p.lib / f"{block}_{c}.lib" for c in ("TT", "SS", "FF")}
    if p.run and all(x.exists() for x in f.values()): return f, p.lef
    f = {c: EARLY / f"{n}_{c}.lib" for c in ("TT", "SS", "FF")}
    if os.environ.get("EARLY") and all(x.exists() for x in f.values()): print("not finished, wires estimated:", n); return f, EARLY / f"{n}.lef"
    return None


have = {n: m for n, p in MAC.items() if (m := models(n, p))}

# instance in the netlist -> (short name, cell)
use = {"u_aon": ("aon", parts.AON)}
for m in range(4):
    use[f"side[1].pair[{m}].u_band"] = (f"band{m}", (parts.BAND0, parts.BAND1)[m % 2])
    for j in (0, 1): use[f"side[1].pair[{m}].strip[{j}].ch.u_ch"] = (f"strip{2 * m + (j if m % 2 else 1 - j)}", parts.STRIP)
for h in (0, 1):
    for k in range(geo.STAGES): use[f"side[1].pair[0].strip[1].ch.u_chain.ch[{h}].step[{k}].u"] = (f"step{h}{k}", parts.STEP)
use = {n: v for n, v in use.items() if v[1] in have}

pin_of = collections.defaultdict(list)                          # net -> [(instance, pin, direction)]
inst, ports = [], []
for name, (short, cell) in use.items():
    c = CELL[name]; con = []
    for port, bits in c["connections"].items():
        d = c["port_directions"][port]
        for i, b in enumerate(bits):
            if isinstance(b, int): pin_of[b].append((short, f"{port}[{i}]" if len(bits) > 1 or f"{port}[0]" in MAC[cell].pins else port, d))
        con.append(f".{port}({{{', '.join(f'n{b}' if isinstance(b, int) else chr(49) + chr(39) + 'b' + str(b) for b in reversed(bits))}}})")
    inst.append(f"  {cell} {short} ({', '.join(con)});")
other = {}                                                      # nets of the whole die: the neighbour that is cut off
for name, c in CELL.items():
    if name in use: continue
    for port, bits in c["connections"].items():
        for i, b in enumerate(bits):
            if b in pin_of: other[b] = (name, f"{port}[{i}]" if len(bits) > 1 else port)
group = collections.defaultdict(list)                           # (instance, name of its port) -> ports of the netlist
for b, p in pin_of.items():
    drv = [x for x in p if x[2] == "output"]
    if drv and len(p) > 1: continue
    d = "output" if drv else "input"
    ports.append((d, f"n{b}"))
    for s, pin, _ in p: group[s, pin.split("[")[0]].append((int((re.findall(r"\[(\d+)\]", pin) or [0])[0]), f"n{b}"))
with open(W / "die.v", "w") as f:
    f.write(f"module die_sta ({', '.join(n for _, n in ports)});\n" + "".join(f"  {d} {n};\n" for d, n in ports) + "\n".join(inst) + "\nendmodule\n")

# wires of the two fields beside a strip
RC = {"M5": (0.0190, 0.164), "M4": (0.0180, 0.178)}              # kohm/um, fF/um, setRC.tcl of the kit; via about 0.015 kohm
bands = [MAC[parts.BAND0], MAC[parts.BAND1]]
spef = ['*SPEF "IEEE 1481-1998"', '*DESIGN "die_sta"', '*DATE "-"', '*VENDOR "-"', '*PROGRAM "sta.py"', '*VERSION "1"', '*DESIGN_FLOW ""', "*DIVIDER /", "*DELIMITER :",
        "*BUS_DELIMITER [ ]", "*T_UNIT 1 PS", "*C_UNIT 1 FF", "*R_UNIT 1 KOHM", "*L_UNIT 1 HENRY", ""]
n_wire = 0
for b, p in pin_of.items():
    who = {s.rstrip("0123456789"): (s, pin, d) for s, pin, d in p}
    if "strip" in who and "band" in who:                         # both know their x: band port of strip j at STRIP_X[j]
        s, pin, _ = who["band"]; j = int(pin.split("[")[1][:-1]) * 2 // {"s_lclk": 2, "s_pl_data": 4096, "s_lp_data": 4096, "s_pl": 92, "s_lp": 88, "s_all": 86, "s_cmd": 18, "s_rsp": 122}[pin.split("[")[0]]
        dx = MAC[use[f"side[1].pair[{s[4]}].u_band"][1]].low[pin] - geo.STRIP_X[j] - MAC[parts.STRIP].up[who["strip"][1]]
    elif "strip" in who and "step" in who:
        s, pin, _ = who["step"]; dx = int(s[4]) * geo.PINS_W + MAC[parts.STEP].up[pin] - MAC[parts.STRIP].low[who["strip"][1]]
    else: continue
    r = geo.JOG * RC["M5"][0] + abs(dx) * RC["M4"][0] + 0.06; c = geo.JOG * RC["M5"][1] + abs(dx) * RC["M4"][1]
    a, z = [f"{s}:{q}" for s, q, d in sorted(p, key=lambda x: x[2] != "output")]
    n_wire += 1
    spef += [f"*D_NET n{b} {c:.3f}", "*CONN", f"*I {a} O", f"*I {z} I", "*CAP", f"1 {a} {c / 2:.3f}", f"2 {z} {c / 2:.3f}", "*RES", f"1 {a} {z} {r:.4f}", "*END", ""]
(W / "die.spef").unlink(missing_ok=True)
if n_wire: (W / "die.spef").write_text("\n".join(spef))      # the reader wants at least one net

def clock_through(t):
    """OpenSTA writes the way of a clock that leaves a macro (a generated clock at an output) as an arc of this pin to itself; the level
    above would take it as 0 ps. Here it becomes what it is: an arc from the clock input to this pin."""
    n = 0
    for port, src in (("clk_o", "clk"), ("pins_clk", "lclk")):
        arc = rf'timing\(\) \{{\s+related_pin : "{port}(?:\[\d\])?";\s+timing_type : (?:rising|falling)_edge;(.*?)\n      \}}'
        t, k = re.subn(arc + r"\s+" + arc, rf'timing() {{\n        related_pin : "{src}";\n        timing_sense : positive_unate;\n        timing_type : combinational;\1\2\n      }}', t, flags=re.S)
        n += k
        assert not re.search(rf'related_pin : "{port}', t), f"arc of {port} not understood"
    return t, n


# models and outlines under the names of the cells here (both bands are called hbf_die_band in their own files)
for n, (lib, lef) in have.items():
    block = n.removesuffix("_0").removesuffix("_1")
    (W / f"{n}.lef").write_text(re.sub(rf"(MACRO|END) {block}\b", rf"\1 {n}", lef.read_text()))
    for c in lib:
        t, k = clock_through(lib[c].read_text())
        if k: print(n, c, "ways of a clock through the macro put right:", k)
        (W / f"{n}_{c}.lib").write_text(t.replace(f"library ({block}_{c})", f"library ({n}_{c})").replace(f'cell ("{block}")', f'cell ("{n}")').replace(f'type ("', f'type ("{n}_').replace('bus_type : "', f'bus_type : "{n}_'))
with open(W / "groups.tcl", "w") as f:                          # P(<instance>,<port>): ports of the netlist where the neighbour is cut off, lowest bit first
    f.write(f"set wires {n_wire}\nset have {{{' '.join(have)}}}\nset inst {{{' '.join(s for s, _ in use.values())}}}\n")
    for (s, port), l in group.items(): f.write(f"set P({s},{port}) {{{' '.join(n for _, n in sorted(l))}}}\n")
print("with models:", ", ".join(have) or "none", "| instances", len(inst), "ports", len(ports), "nets", len(pin_of), "wires", n_wire)
