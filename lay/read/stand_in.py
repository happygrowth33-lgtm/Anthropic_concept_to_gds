#!/usr/bin/env python3
"""Stand-ins for macros whose layout is not there yet, so that hbf_rd_core can be tried on level 2 before they come:
  python3 read/stand_in.py <block> <width> <height> <window file> [<earlier run of the block> [port that is gone | +new_port=i1 or o5] ...]
writes read/stand/<block>/ in the shape of a finished run (results/asap7/<block>/base/{<block>.lef, <block>_typ.lib,
6_final.gds}, views/<block>_{TT,SS,FF}.lib); give its absolute path in MACROS of lay.py add. Outline and pins as planned (the
places of pins_window.tcl to within a track), power on M5 as flow/pdn.tcl draws it, M1 to M5 taken, an outline as GDS.
Timing, one number per port: with an earlier run the better one of what it had (typ.lib) and what flow/<block>.sdc allows the new
one (budgets out_after, in_after at 900 ps); without one ASSUMED: registers at every pin behind a clock tree of 170 ps at TT,
so setup -100, hold 170, clock to output 280 ps. Corners as the cells (SS 1.52, FF 0.72)."""
import math, re, sys
from pathlib import Path
import fnmatch, subprocess
import klayout.db as db

LAY = Path(__file__).resolve().parents[1]
PORTS = {"hbf_ecc_dec": dict(clk="i1", rst_n="i1", v="i1", tag="i7", code="i576", o_v="o1", o_tag="o7", o_ncorr="o3", o_uecc="o1", o_erased="o1", o_data="o512")}
SCALE = {"TT": 1.0, "SS": 1.52, "FF": 0.72}
SETUP, HOLD, TCO = -100.0, 170.0, 280.0
TRACK = {"M3": (0.036, 0.009), "M4": (0.048, 0.012), "M5": (0.048, 0.012)}


LATENCY = {"hbf_rd_port": 170.0, "hbf_rd_dir": 145.0}     # IO_LATENCY of the runs (read/add.sh)


def budget(block, run, ports):
    """port -> (setup, hold, clock to output) at the pin, ps at TT"""
    lat, old, allow = LATENCY[block], {}, {}
    lib = LAY / f"runs/{run}/results/asap7/{block}/base/{block}_typ.lib"
    for l in subprocess.run([sys.executable, str(LAY / "read/pins_time.py"), str(lib)], capture_output=True, text=True).stdout.splitlines():
        f = l.split(); k = {"setup_rising": 0, "hold_rising": 1, "rising_edge": 2}.get(f[1])
        if k is not None: old.setdefault(f[0], [None] * 3)[k] = float(l.split("..")[1].split("ps")[0])
    for m in re.finditer(r"^(out|in)_after\s+([\d.]+)\s+\{([^}]*)\}", (LAY / f"flow/{block}.sdc").read_text(), re.M):
        for pat in m[3].split():
            for n in ports:
                if fnmatch.fnmatch(n, pat): allow[n] = (1 - float(m[2])) * 900 + (lat if m[1] == "out" else -lat)
    res = {}
    for n, (out, _) in ports.items():
        s, h, q = old.get(n, [None] * 3); a = allow.get(n)
        v = [x for x in ((q if out else s), a) if x is not None] or [TCO if out else SETUP]
        res[n] = (None, None, min(v)) if out else (min(v), HOLD if h is None else h, None)
    return res


def ports_of(run, gone):
    """name -> (is output, bits) out of the netlist of an earlier run"""
    b = run.split("_asap7")[0]; out = {}
    for m in re.finditer(r"^  (input|output) (?:\[(\d+):0\] )?\\?([\w$]+) *;", (LAY / f"runs/{run}/results/asap7/{b}/base/1_2_yosys.v").read_text(), re.M):
        if m[3] not in gone: out[m[3]] = (m[1] == "output", None if m[2] is None else int(m[2]) + 1)
    for g in gone:
        if g[0] == "+": n, d = g[1:].split("="); out[n] = (d[0] == "o", None if d[1:] == "1" else int(d[1:]))
    return out


def places(wfile, ports, w):
    """name, side, layer, x (or y) of every bit: evenly on the tracks of its window that no M5 stripe covers"""
    left = set(ports); out = []; strap = set(); x = 1.08 + 0.276
    while x < w - 1.08:
        for c in (x, x + 0.096): strap |= {round((c + d - 0.012) / 0.048) for d in (-0.048, 0, 0.048)}
        x += 2.688
    for line in Path(wfile).read_text().splitlines():
        f = line.split("#")[0].split()
        if len(f) < 5: continue
        side, layer, a, b = f[0], f[1], float(f[2]), float(f[3]); p, o = TRACK[layer]; bits = []
        for n in f[4:]:
            m = re.fullmatch(r"(\w+)\[(\d+):(\d+)\]", n)
            if m:
                lo, hi = int(m[2]), int(m[3]); bits += [f"{m[1]}[{i}]" for i in (range(lo, hi + 1) if lo <= hi else range(lo, hi - 1, -1))]; left.discard(m[1]); continue
            left.remove(n); k = ports[n][1]; bits += [n] if k is None else [f"{n}[{i}]" for i in range(k)]
        lo, hi = math.ceil((min(a, b) - o) / p - 1e-6), math.floor((max(a, b) - o) / p + 1e-6)
        free = [i for i in range(lo, hi + 1) if not (layer == "M5" and side in ("top", "bottom") and i in strap)]
        assert len(free) >= len(bits), (line, len(free), len(bits))
        at = [free[round(i * (len(free) - 1) / max(1, len(bits) - 1))] for i in range(len(bits))] if len(bits) > 1 else [free[len(free) // 2]]
        assert len(set(at)) == len(at), line
        out += [(n, side, layer, round(o + p * t, 3)) for n, t in zip(bits, at if a <= b else at[::-1])]
    assert not left, f"without a window: {left}"
    return out


def lef(block, w, h, ps, ports):
    o = [f"VERSION 5.8 ;\nBUSBITCHARS \"[]\" ;\nDIVIDERCHAR \"/\" ;\nUNITS\n    DATABASE MICRONS 1000 ;\nEND UNITS\n\nMACRO {block}\n  FOREIGN {block} 0 0 ;\n  CLASS BLOCK ;\n  SIZE {w} BY {h} ;"]
    for n, side, layer, t in ps:
        half = {"M3": 0.009, "M4": 0.012, "M5": 0.012}[layer]; y0, y1 = (0, 0.084) if side == "bottom" else (h - 0.084, h)
        o.append(f"  PIN {n}\n    DIRECTION {'OUTPUT' if ports[n.split('[')[0]][0] else 'INPUT'} ;\n    USE {'CLOCK' if n == 'clk' else 'SIGNAL'} ;\n    PORT\n      LAYER {layer} ;\n"
                 f"        RECT  {t - half:.3f} {y0:.3f} {t + half:.3f} {y1:.3f} ;\n    END\n  END {n}")
    for net, use, dx in (("VDD", "POWER", 0.0), ("VSS", "GROUND", 0.096)):
        o.append(f"  PIN {net}\n    DIRECTION INOUT ;\n    USE {use} ;\n    PORT\n      LAYER M5 ;")
        x = 1.08 + 0.276 + dx
        while x + 0.012 <= w - 1.08: o.append(f"        RECT  {x - 0.012:.3f} 1.080 {x + 0.012:.3f} {h - 1.08:.3f} ;"); x += 2.688
        o.append(f"    END\n  END {net}")
    o.append("  OBS")
    for m in ("M1", "M2", "M3", "M4", "M5"): o.append(f"    LAYER {m} ;\n     RECT  0 0 {w} {h} ;")
    o.append(f"  END\nEND {block}\nEND LIBRARY\n")
    return "\n".join(o)


def model(block, corner, ps, ports, area, num=None):
    s = SCALE[corner]; v, t = {"TT": (0.7, 25), "SS": (0.63, 100), "FF": (0.77, 0)}[corner]
    sc = lambda x: f"values(\"{x:.3f}\");"
    o = [f"library ({block}_{corner}) {{\n  delay_model : table_lookup;\n  capacitive_load_unit (1,fF);\n  leakage_power_unit : 1pW;\n  current_unit : \"1mA\";\n"
         f"  pulling_resistance_unit : \"1kohm\";\n  time_unit : \"1ps\";\n  voltage_unit : \"1v\";\n  input_threshold_pct_rise : 50;\n  input_threshold_pct_fall : 50;\n"
         "  output_threshold_pct_rise : 50;\n  output_threshold_pct_fall : 50;\n  slew_lower_threshold_pct_rise : 10;\n  slew_lower_threshold_pct_fall : 10;\n"
         f"  slew_upper_threshold_pct_rise : 90;\n  slew_upper_threshold_pct_fall : 90;\n  nom_process : 1.0;\n  nom_temperature : {t};\n  nom_voltage : {v};\n"
         f"  cell ({block}) {{\n    area : {area:.3f};\n    interface_timing : true;\n    is_macro_cell : true;\n    pin(clk) {{ direction : input; clock : true; capacitance : 5.0; max_transition : 320.0;\n" + "".join(
         f"      timing() {{ timing_sense : positive_unate; timing_type : {k}_clock_tree_path; cell_rise(scalar) {{ {sc(LATENCY.get(block, 170.0) * s)} }} cell_fall(scalar) {{ {sc(LATENCY.get(block, 170.0) * s)} }} }}\n"
         for k in ("min", "max")) + "    }"]
    types = "".join(f"  type (\"{b}\") {{ base_type : array; data_type : bit; bit_width : {k}; bit_from : {k - 1}; bit_to : 0; downto : true; }}\n" for b, (_, k) in ports.items() if k)
    o[0] = o[0].replace(f"  cell ({block})", types + f"  cell ({block})")
    last = ""
    for n, *_ in sorted(ps, key=lambda p: (p[0].split("[")[0], int((p[0] + "[0").split("[")[1].rstrip("]")))):
        if n == "clk": continue
        b = n.split("[")[0]; setup, hold, tco = num[b] if num else (SETUP, HOLD, TCO)
        if b != last:
            if last and ports[last][1]: o.append("    }")
            if ports[b][1]: o.append(f"    bus(\"{b}\") {{ bus_type : \"{b}\"; direction : {'output' if ports[b][0] else 'input'};")
            last = b
        if ports[b][0]:
            o.append(f"    pin(\"{n}\") {{ direction : output; max_capacitance : 46.0;\n      timing() {{ related_pin : \"clk\"; timing_type : rising_edge; timing_sense : non_unate;\n"
                     f"        cell_rise(scalar) {{ {sc(tco * s)} }} cell_fall(scalar) {{ {sc(tco * s)} }}\n        rise_transition(scalar) {{ {sc(20 * s)} }} fall_transition(scalar) {{ {sc(20 * s)} }} }} }}")
        else:
            o.append(f"    pin(\"{n}\") {{ direction : input; capacitance : 1.0; max_transition : 320.0;\n"
                     f"      timing() {{ related_pin : \"clk\"; timing_type : hold_rising; rise_constraint(scalar) {{ {sc(hold * s)} }} fall_constraint(scalar) {{ {sc(hold * s)} }} }}\n"
                     f"      timing() {{ related_pin : \"clk\"; timing_type : setup_rising; rise_constraint(scalar) {{ {sc(setup * s)} }} fall_constraint(scalar) {{ {sc(setup * s)} }} }} }}")
    if ports[last][1]: o.append("    }")
    o.append("  }\n}\n")
    return "\n".join(o)


if __name__ == "__main__":
    block, w, h, wfile = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
    run, gone = sys.argv[5] if len(sys.argv) > 5 else "", sys.argv[6:]
    top = LAY / "read/stand" / block
    base = top / "results/asap7" / block / "base"; base.mkdir(parents=True, exist_ok=True); (top / "views").mkdir(exist_ok=True)
    ports = ports_of(run, gone) if run else {n: (d[0] == "o", None if d[1:] == "1" else int(d[1:])) for n, d in PORTS[block].items()}
    ps = places(wfile, ports, w); want = sum(k or 1 for _, k in ports.values())
    assert len(ps) == want and len({p[0] for p in ps}) == want, (len(ps), want)
    (base / f"{block}.lef").write_text(lef(block, w, h, ps, ports))
    num = budget(block, run, ports) if run else None
    (base / f"{block}_typ.lib").write_text(model(block, "TT", ps, ports, w * h, num).replace(f"library ({block}_TT)", f"library ({block}_typ)"))
    for c in SCALE: (top / "views" / f"{block}_{c}.lib").write_text(model(block, c, ps, ports, w * h, num))
    ly = db.Layout(); ly.dbu = 0.001; cell = ly.create_cell(block)
    cell.shapes(ly.layer(235, 0)).insert(db.Box(0, 0, int(round(w * 1000)), int(round(h * 1000))))
    ly.write(str(base / "6_final.gds"))
    print(f"{top}: {len(ps)} pins, {w} x {h} um, timing {'of ' + run + ' and the budgets' if run else 'assumed'}")
