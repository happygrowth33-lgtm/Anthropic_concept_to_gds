"""Outlines of the macros of the strip for its trial, before the real ones exist: LEF, Liberty (TT, SS, FF), GDS (one box) in the folders
in which a finished run has them, and boxes.sv with the black boxes for the synthesis.     outline.py <out folder> [block ...]

From the floor plan (plan/channel.json, plan/pins/<block>.txt) and the ports of the RTL (chan/b1/ports.json, written by boxes.sh).
Assumed, typical corner, times from the clock pin: a register at every pin, 200 ps from its clock to the pin, 200 ps from the pin to it
(sum of wire and gates; real cores want up to 700 ps at single pins, see late_pins.py), 5 fF and edges of up to 320 ps at the inputs; TREE = delay of the
clock tree inside; metals 1 to 7 are used up, M7 stripes 0.288 wide are the power pins."""
import json, os, re, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__)); LAY = os.path.dirname(HERE)
sys.path.insert(0, f"{LAY}/plan"); import channel as plan
TREE = {"ucie_adapter_wrap": 300, "hbf_link_dev": 450, "hbf_route": 300, "hbf_rd_core": 850, "hbf_wr_ctl": 350, "hbf_mgt": 250, "hbf_blk": 450, "hbf_boot": 300, "hbf_dat": 600}
# corner: gates, clock tree (both measured on finished cores, notes_lay_chan.md), volts, degrees
CORNER = {"TT": (1.0, 1.0, 0.70, 25), "SS": (1.40, 1.32, 0.63, 100), "FF": (0.77, 0.81, 0.77, 0)}
PITCH = {"M3": (0.036, 0.009, 0.018), "M4": (0.048, 0.012, 0.024), "M5": (0.048, 0.012, 0.024), "M6": (0.064, 0.016, 0.032), "M7": (0.064, 0.016, 0.032)}    # pitch, first track, width
CLOCKS = {"clk", "ck_th_i", "ck_th_o"}


def ports():
    """block -> port -> (direction, width)"""
    out = {}
    for q in json.load(open(f"{HERE}/b1/ports.json")).values():
        for inst, pp in q.items():
            b = {"u_adapter": "ucie_adapter_wrap", "u_link": "hbf_link_dev", "u_route": "hbf_route", "u_rd": "hbf_rd_core", "u_ctl": "hbf_wr_ctl", "u_mgt": "hbf_mgt",
                 "u_blk": "hbf_blk", "u_boot": "hbf_boot", "u_dat": "hbf_dat"}.get(inst)
            if b: out[b] = {p: (v[0], v[1]) for p, v in pp.items()}
    return out


def places(b, w, h):
    """pin -> layer, rectangle; spread over the tracks of its window as flow/pins_window.tcl does it (no straps here)"""
    out = {}
    for e, l, a, c, names in plan.P[b]:
        p, o, wd = PITCH[l]; lo, hi = min(a, c), max(a, c)
        t = [i for i in range(int((lo - o) / p + 0.999999), int((hi - o) / p + 1e-6) + 1)]
        if a > c: t.reverse()
        pins = plan.expand(b, names); assert len(pins) <= len(t), (b, e, l, a)
        for k, n in enumerate(pins):
            x = o + p * t[int(k * (len(t) - 1) / (len(pins) - 1)) if len(pins) > 1 else len(t) // 2]
            r = {"top": (x - wd / 2, h - 0.084, x + wd / 2, h), "bottom": (x - wd / 2, 0, x + wd / 2, 0.084), "left": (0, x - wd / 2, 0.084, x + wd / 2), "right": (w - 0.084, x - wd / 2, w, x + wd / 2)}[e]
            out[n] = (l, r)
    return out


def lef(b, w, h, pp):
    at = places(b, w, h)
    o = [f'VERSION 5.8 ;\nBUSBITCHARS "[]" ;\nDIVIDERCHAR "/" ;\nUNITS\n  DATABASE MICRONS 1000 ;\nEND UNITS\n\nMACRO {b}\n  FOREIGN {b} 0 0 ;\n  CLASS BLOCK ;\n  SIZE {w} BY {h} ;\n  SYMMETRY X Y ;']
    for p, (d, n) in pp.items():
        for pin in [p] if n == 1 else [f"{p}[{i}]" for i in range(n)]:
            l, r = at[pin]
            o.append(f"  PIN {pin}\n    DIRECTION {d} ;\n    USE {'CLOCK' if p in CLOCKS else 'SIGNAL'} ;\n    PORT\n      LAYER {l} ;\n        RECT {' '.join(f'{v:.4f}' for v in r)} ;\n    END\n  END {pin}")
    for net, first in (("VDD", 1.504), ("VSS", 1.504 + 0.384)):                      # as in the power grid of the cores (flow/hbf_wr_cores_pdn.tcl)
        o.append(f"  PIN {net}\n    DIRECTION INOUT ;\n    USE {'POWER' if net == 'VDD' else 'GROUND'} ;\n    PORT\n      LAYER M7 ;")
        x = 0.54 + first
        while x + 0.144 < w - 0.54: o.append(f"        RECT {x - 0.144:.3f} 0.54 {x + 0.144:.3f} {h - 0.54:.3f} ;"); x += 4.32
        o.append(f"    END\n  END {net}")
    o.append("  OBS\n" + "\n".join(f"    LAYER M{i} ;\n      RECT 0.54 0 {w - 0.54:.3f} {h} ;" for i in range(1, 8)) + f"\n  END\nEND {b}\n\nEND LIBRARY\n")
    return "\n".join(o)


def lib(b, w, h, pp, c):
    k, kt, v, t = CORNER[c]; tree = TREE[b] * kt
    size = sorted({n for _, n in pp.values() if n > 1})
    o = [f'library ({b}_{c}) {{\n  delay_model : table_lookup;\n  capacitive_load_unit (1,fF);\n  leakage_power_unit : 1pW;\n  current_unit : "1mA";\n  pulling_resistance_unit : "1kohm";\n  time_unit : "1ps";\n  voltage_unit : "1v";\n'
         "  input_threshold_pct_rise : 50;\n  input_threshold_pct_fall : 50;\n  output_threshold_pct_rise : 50;\n  output_threshold_pct_fall : 50;\n  slew_lower_threshold_pct_rise : 10;\n"
         "  slew_lower_threshold_pct_fall : 10;\n  slew_upper_threshold_pct_rise : 90;\n  slew_upper_threshold_pct_fall : 90;\n  slew_derate_from_library : 1.0;\n"
         f"  nom_process : 1.0;\n  nom_temperature : {t}.0;\n  nom_voltage : {v};\n"
         '  lu_table_template(load) { variable_1 : total_output_net_capacitance; index_1("1.44, 11.52, 46.08"); }']
    o += [f'  type (b{n}) {{ base_type : array; data_type : bit; bit_width : {n}; bit_from : {n - 1}; bit_to : 0; }}' for n in size]
    o.append(f'  cell ("{b}") {{\n    area : {w * h:.3f};\n    is_macro_cell : true;\n    interface_timing : true;')
    row = lambda name, vals: f'{name}(load) {{ values("{", ".join(f"{x:.1f}" for x in vals)}"); }}'
    one = lambda name, x: f'{name}(scalar) {{ values("{x:.1f}"); }}'
    out = lambda base: " ".join(row(f"cell_{e}", [base + 0.6 * k * q for q in (1.44, 11.52, 46.08)]) + " " + row(f"{e}_transition", [8 * k + 1.2 * k * q for q in (1.44, 11.52, 46.08)]) for e in ("rise", "fall"))
    for p, (d, n) in pp.items():
        head = f'    pin("{p}") {{' if n == 1 else f'    bus("{p}") {{ bus_type : b{n};'
        if p in ("clk",):
            lat = "".join(f'\n      timing() {{ timing_type : {m}_clock_tree_path; timing_sense : positive_unate; ' + " ".join(one(f"cell_{e}", x) for e in ("rise", "fall")) + " }" for m, x in (("min", tree - 40 * kt), ("max", tree)))
            o.append(f"{head} direction : input; clock : true; capacitance : 2.0;{lat} }}")
        elif p == "ck_th_i": o.append(f"{head} direction : input; capacitance : 2.0; }}")
        elif p == "ck_th_o": o.append(f'{head} direction : output; max_capacitance : 46.08;\n      timing() {{ related_pin : "ck_th_i"; timing_sense : positive_unate; timing_type : combinational; {out(550 * k)} }} }}')
        elif d == "INPUT":
            kinds = ("recovery", "removal") if p == "rst_n" else ("setup", "hold")
            su, ho = 200 * k - tree, tree - 60 * k                                  # the data have 60 ps at least from the pin to the register
            r = "rise_constraint", "fall_constraint"
            o.append(f"{head} direction : input; capacitance : 5.0; max_transition : 320.0;" + "".join(f'\n      timing() {{ related_pin : "clk"; timing_type : {kd}_rising; {one(r[0], x)} {one(r[1], x)} }}' for kd, x in zip(kinds, (su, ho))) + " }")
        else: o.append(f'{head} direction : output; max_capacitance : 46.08; max_transition : 320.0;\n      timing() {{ related_pin : "clk"; timing_type : rising_edge; {out(tree + 200 * k)} }} }}')
    return "\n".join(o) + "\n  }\n}\n"


def gds(b, w, h):
    rec = lambda t, dt, data=b"": struct.pack(">HBB", 4 + len(data), t, dt) + data
    name = b.encode() + b"\0" * (len(b) % 2); date = struct.pack(">12H", *[2026, 1, 1, 0, 0, 0] * 2)
    real = lambda x: struct.pack(">Q", {1e-3: 0x3E4189374BC6A7F0, 1e-9: 0x3944B82FA09B5A54}[x])
    xy = struct.pack(">10i", *[int(round(v * 1000)) for v in (0, 0, w, 0, w, h, 0, h, 0, 0)])
    return (rec(0, 2, struct.pack(">H", 600)) + rec(1, 2, date) + rec(2, 6, name) + rec(3, 5, real(1e-3) + real(1e-9)) + rec(5, 2, date) + rec(6, 6, name) + rec(8, 0)
            + rec(13, 2, struct.pack(">H", 235)) + rec(14, 2, struct.pack(">H", 5)) + rec(16, 3, xy) + rec(17, 0) + rec(7, 0) + rec(4, 0))


if __name__ == "__main__":
    root = sys.argv[1]; every = ports(); boxes = []
    for b in every if len(sys.argv) < 3 else sys.argv[2:]:
        pp = every[b]; w, h = plan.B[b][2:4]
        base = f"{root}/{b}/results/asap7/{b}/base"; os.makedirs(base, exist_ok=True); os.makedirs(f"{root}/{b}/views", exist_ok=True)
        open(f"{base}/{b}.lef", "w").write(lef(b, w, h, pp))
        for c in CORNER: open(f"{root}/{b}/views/{b}_{c}.lib", "w").write(lib(b, w, h, pp, c))
        open(f"{base}/{b}_typ.lib", "w").write(lib(b, w, h, pp, "TT")); open(f"{base}/6_final.gds", "wb").write(gds(b, w, h))
        print(f"{b}: {w} x {h} um, {sum(n for _, n in pp.values())} pins")
    for b, pp in every.items():
        boxes.append(f"(* blackbox *) module {b} (\n    " + ",\n    ".join(f"{'input  wire' if d == 'INPUT' else 'output wire'} {'' if n == 1 else f'[{n - 1}:0] '}{p}" for p, (d, n) in pp.items()) + "\n);\nendmodule\n")
    open(f"{root}/boxes.sv", "w").write("// made by lay/chan/outline.py: the macros of the strip as black boxes, buses as flat vectors\n" + "\n".join(boxes))
