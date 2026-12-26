#!/usr/bin/env python3
"""Outlines of cores that are not laid out yet, for a trial of the level above:   outline.py <block> ...   -> outl/<block>/ like a finished run.
Ports from the trial of the pins (try/<run>/stub.v), their places from its pins.txt; Liberty and GDS as in lay/chan/outline.py, whose assumptions
hold here, too: a register at every pin, 200 ps from its clock to the pin and 200 ps from the pin to it, TREE = delay of the clock tree inside."""
import re, sys
from pathlib import Path
N = Path(__file__).resolve().parent; sys.path.insert(0, str(N.parent / "chan"))
import outline as o
TREE = {"npu_rd_lane": 350, "npu_link_host": 250, "npu_act_seg": 250, "npu_edge_a": 250, "npu_edge_b": 250, "npu_mid_core": 250, "npu_hbm_end": 200, "npu_flash_end": 800, "npu_spine": 0, "mac_tile_fp4_core": 1250, "attn_group": 250, "attn_head": 250, "attn_turn": 0, "attn_trunk": 0, "attn_spine": 0}      # assumed
o.TREE.update(TREE)


def ports(v):
    pp = {}
    for d, a, b, n in re.findall(r"^\s*(input|output)\s+(?:wire\s+)?(?:\[(\d+):(\d+)\]\s+)?(\w+)\s*;", v, re.M): pp[n] = (d.upper(), int(a) - int(b) + 1 if a else 1)
    return pp


def lef(b, w, h, pp, at):
    out = [f'VERSION 5.8 ;\nBUSBITCHARS "[]" ;\nDIVIDERCHAR "/" ;\nUNITS\n  DATABASE MICRONS 1000 ;\nEND UNITS\n\nMACRO {b}\n  FOREIGN {b} 0 0 ;\n  CLASS BLOCK ;\n  SIZE {w} BY {h} ;\n  SYMMETRY X Y ;']
    for p, (d, n) in pp.items():
        for pin in [p] if n == 1 else [f"{p}[{i}]" for i in range(n)]:
            l, x, y = at[pin]; wd = o.PITCH[l][2] / 2
            r = (x - 0.042, y - wd, x + 0.042, y + wd) if l in ("M4", "M6") else (x - wd, y - 0.042, x + wd, y + 0.042)
            out.append(f"  PIN {pin}\n    DIRECTION {d} ;\n    USE {'CLOCK' if p in o.CLOCKS else 'SIGNAL'} ;\n    PORT\n      LAYER {l} ;\n        RECT {' '.join(f'{v:.4f}' for v in r)} ;\n    END\n  END {pin}")
    for net, first in (("VDD", 1.504), ("VSS", 1.888)):                             # npu_cores.mk
        out.append(f"  PIN {net}\n    DIRECTION INOUT ;\n    USE {'POWER' if net == 'VDD' else 'GROUND'} ;\n    PORT\n      LAYER M7 ;")
        x = 0.54 + first
        while x + 0.144 < w - 0.54: out.append(f"        RECT {x - 0.144:.3f} 0.54 {x + 0.144:.3f} {h - 0.54:.3f} ;"); x += 5.4
        out.append(f"    END\n  END {net}")
    out.append("  OBS\n" + "\n".join(f"    LAYER M{i} ;\n      RECT 0.54 0 {w - 0.54:.3f} {h} ;" for i in range(1, 8)) + f"\n  END\nEND {b}\n\nEND LIBRARY\n")
    return "\n".join(out)


def from_strip(b):
    """The FP4 tile and the spine: ports as npu_strip connects them (strip.json), places by the rules of their flow files."""
    import json, joints
    c = next(c for c in json.loads((N / "strip.json").read_text())["modules"]["npu_strip"]["cells"].values() if c["type"] == b)
    pp = {p: (c["port_directions"][p].upper(), len(v)) for p, v in c["connections"].items()}
    if b == "mac_tile_fp4_core":
        at = joints.tile(); n = {}
        for q in at: k = q.split("[")[0]; n[k] = n.get(k, 0) + 1
        return pp | {k: ("OUTPUT", v) for k, v in n.items() if k not in pp}, *joints.TILE, at           # x_req is not connected
    q = [l.split() for l in (N.parent / "flow/npu_spine_places.txt").read_text().splitlines()]; h = float(q[0][1]); root = float(q[1][2]) + 8
    at = {a[0]: ("M4", 5.142, float(a[1])) if a[1] != "top" else ("M7", 3.024, h - 0.042) if a[0] == "ck_f" else ("M5", 3.372, h - 0.042) for a in q[2:] if a[0] != "keep"}
    return pp, 5.184, h, at | {"clk": ("M7", 3.024, root), "rst_n": ("M7", 3.664, root)}


def spine_wish(k, total=2600):
    """arrival of the clock at the pins of npu_spine as npu_spine_places.txt wants it: rise, fall, edge"""
    ps = {q.split()[0]: float(q.split()[2]) for q in (N.parent / "flow/npu_spine_places.txt").read_text().splitlines() if q.startswith("ck_")}
    return {p: ((total - v) * k, (total - v) * k, 30 * k) for p, v in ps.items()}


def spine_views(run, m):
    """The finished spine: models with the arrivals measured by spine_model.py, {(port, "rise" | "fall", corner): (ps, edge)}"""
    pp, w, h, _ = from_strip("npu_spine"); views = run / "views"; views.mkdir(exist_ok=True)
    for c in o.CORNER:
        t = spine_lib(o.lib("npu_spine", w, h, pp, c), {p: (m[p, "rise", c][0], m[p, "fall", c][0], m[p, "rise", c][1]) for p, e, x in m if x == c and p.startswith("ck_")})
        (views / f"npu_spine_{c}.lib").write_text(t)
        if c == "TT": (run / "results/asap7/npu_spine/base/npu_spine_typ.lib").write_text(t)
    print("models of npu_spine written:", views)


def spine_lib(t, ps):
    """clk -> ck_*: a path of gates; the model of chan/outline.py has a register there"""
    bus = {}
    for p, v in ps.items(): bus.setdefault(p.split("[")[0], []).append((p, v))
    arc = lambda v: f'timing() {{ related_pin : "clk"; timing_sense : positive_unate; timing_type : combinational; cell_rise(scalar) {{ values("{v[0]:.1f}"); }} cell_fall(scalar) {{ values("{v[1]:.1f}"); }} rise_transition(scalar) {{ values("{v[2]:.1f}"); }} fall_transition(scalar) {{ values("{v[2]:.1f}"); }} }}'
    for p, l in bus.items():
        i = t.index(f'bus("{p}")') if "[" in l[0][0] else t.index(f'pin("{p}")'); i = t.rindex("\n", 0, i) + 1; d = 0
        for j in range(i, len(t)):
            d += (t[j] == "{") - (t[j] == "}")
            if t[j] == "}" and d == 0: break
        one = [f'      pin("{q}") {{ direction : output; max_capacitance : 138; {arc(v)} }}' for q, v in l]
        t = t[:i] + (f'    bus("{p}") {{ bus_type : b{len(l)}; direction : output;\n' + "\n".join(one) + "\n    }" if "[" in l[0][0] else "\n".join(one)) + t[j + 1:]
    return t


def main():
    for b in sys.argv[1:]:
        if b in ("mac_tile_fp4_core", "npu_spine"): pp, w, h, at = from_strip(b)
        else:
            t = N / f"try/{b}_asap7_1000_cg"; v = (t / "stub.v").read_text(); v = v[v.index(f"module {b}("):]; pp = ports(v[:v.index("endmodule")]); lines = (t / "pins.txt").read_text().splitlines()
            w, h = map(float, lines[0].split()[1:]); at = {q.split()[0]: (q.split()[1], *map(float, q.split()[2:])) for q in lines[1:]}
        lib = (lambda *a: spine_lib(o.lib(*a), spine_wish(o.CORNER[a[-1]][0]))) if b == "npu_spine" else o.lib
        base = N / f"outl/{b}/results/asap7/{b}/base"; views = N / f"outl/{b}/views"
        base.mkdir(parents=True, exist_ok=True); views.mkdir(parents=True, exist_ok=True)
        (base / f"{b}.lef").write_text(lef(b, w, h, pp, at)); (base / f"{b}_typ.lib").write_text(lib(b, w, h, pp, "TT")); (base / "6_final.gds").write_bytes(o.gds(b, w, h))
        for c in o.CORNER: (views / f"{b}_{c}.lib").write_text(lib(b, w, h, pp, c))
        print(f"{b}: {w} x {h} um, {sum(n for _, n in pp.values())} pins")


if __name__ == "__main__": main()
