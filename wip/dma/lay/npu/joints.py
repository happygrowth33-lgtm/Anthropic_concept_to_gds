#!/usr/bin/env python3
"""Do the cores of a channel strip meet? Every wire between two blocks has a pin on either side of a gap: both must stand on the same track of the same
layer, then a straight piece of metal joins them.

  python3 joints.py [net]      net: read the wires of npu_strip out of the RTL again (yosys, a minute)
  python3 joints.py places     write flow/npu_strip_place.txt and flow/npu_spine_places.txt: the blocks, and where npu_spine has to meet their pins
Pins: the abstract of a finished run (lay/runs/<run>), else the trial of the pins (try/<run>/pins.txt, made by pins_all.sh); for the FP4 tile the file
in which the flow of the present run keeps them."""
import json, re, subprocess, sys
from collections import Counter, defaultdict
from pathlib import Path
N = Path(__file__).resolve().parent; L = N.parent; S = L.parent
CORES = ["npu_act_seg", "npu_edge_a", "npu_edge_b", "npu_mid_core", "npu_hbm_end"]
FLASH = {"ul_v_i": "l_v", "ul_d_i": "l_d", "um_i": "um", "dm_o": "lc"}      # ports of npu_strip and what npu_flash_end calls them
DM = [("lc", 40), ("cu_k", 3), ("cu_d", 128)]                              # dm_o goes to three of its ports (npu_channel); nobody reads the rest
SPINE = 5.184                                   # the frame of the cores begins behind it
W = 641.952
GAP = 1.296                                     # between blocks above each other, um; steps of 0.432
TILE = (398.736, 3011.472); SEG_H, SEG_P, TX = 743.04, 744.384, 244.944
F = L / "flow"; GROUP_Y = float(re.search(r"\[expr \{([\d.]+) \+", (F / "mac_tile_fp4_core_macros.tcl").read_text())[1])       # lower edge of the lowest group


def netlist():
    out = N / "strip.json"
    if "net" in sys.argv or not out.exists():
        r = "/r/rtl"
        W_ = L / "rtl_npu"
        src = [W_ / "rtl/engine/eng_pkg.sv"] + [f for d in ("rtl/engine", "rtl/vec", "rtl", "rtl/npu") for f in sorted((W_ / d).glob("*.sv")) if f.name != "eng_pkg.sv"]
        files = " ".join(f"/r/{f.relative_to(W_)}" for f in src)
        box = " ".join(f"--blackboxed-module {b}" for b in CORES + ["npu_spine", "mac_tile_fp4_core"])
        subprocess.run(["docker", "run", "--rm", "--cpus", "1", "--cpu-shares", "2048", "--memory", "900m", "-v", f"{L}/rtl_npu:/r:ro", "-v", f"{N}:/w", "openroad/orfs:latest", "bash", "-lc",
                        f"cd /OpenROAD-flow-scripts/flow && source ../env.sh >/dev/null 2>&1; yosys -m slang -p 'read_slang -D SYNTHESIS --top npu_strip {box} {files}; write_json /w/strip.json' | grep -i -B2 -A6 error | head -40"], check=True)
    m = json.loads(out.read_text())["modules"]["npu_strip"]
    same = {y: a for c in m["cells"].values() if c["type"] == "$buf" for a, y in zip(c["connections"]["A"], c["connections"]["Y"])}    # an assignment gives the wire
    def one(n):                                                                                                                       # a second number
        while n in same: n = same[n]
        return n
    for c in m["cells"].values(): c["connections"] = {p: [one(n) for n in b] for p, b in c["connections"].items()}
    for p in m["ports"].values(): p["bits"] = [one(n) for n in p["bits"]]
    return m["cells"], m["ports"]


def tile():
    """Pins of the FP4 tile, which has no layout yet, as mac_tile_fp4_core_pins.tcl will place them. Names and x of the weights and sums: run 17."""
    f = next(S.glob("pnr17/mac_tile_fp4_core_asap7_1000_ROWS32XA_W12/**/3_2_place_iop.tcl")); w, h = TILE; p = {}; rest = []
    seg = dict((int(a), float(b)) for a, b in (q.split()[:2] for q in (F / "npu_act_seg_y.txt").read_text().splitlines() if q[:1].isdigit()))
    adr = {(int(a), int(b)): float(c) for a, b, c in (q.split() for q in (F / "npu_tile_addr_y.txt").read_text().splitlines()[1:])}
    m4 = "npu_tile_addr_y" in (F / "mac_tile_fp4_core_pins.tcl").read_text()                  # as asked for on 25 December, 15:36
    for n, x in re.findall(r"place_pin -pin_name \{(\S+)\} -layer M\d -location \{([\d.]+)", f.read_text()):
        k, i = re.match(r"(\w+)(?:\[(\d+)\])?", n).groups(); i = int(i or 0); low = lambda g: GROUP_Y + (3 - g) * SEG_P
        if k in ("w_data", "y_data"): p[n] = ("M5", float(x), h - 0.042)
        elif k == "x_rdata": p[n] = ("M4", 0.042, low(i // 576) + seg[i % 576])
        elif k in ("x_re", "x_raddr"):
            t, b = (i, 0) if k == "x_re" else (i // 12, 1 + i % 12)
            p[n] = ("M4", 0.042, low(t // 8) + adr[t % 8, b]) if m4 else ("M6", 0.042, 0.016 + 0.064 * round((low(t // 8) + 0.432 + (7 - t % 8) * 92.88 + 45.9 + (b - 6) * 0.64) / 0.064))
        elif k == "clk": p[n] = ("M4", 0.042, 0.012 + 0.048 * 31062)
        else: rest.append(n)
    for k, n in enumerate(sorted(rest, key=lambda q: [int(a) if a.isdigit() else a for a in re.split(r"(\d+)", q)])): p[n] = ("M4", 0.042, 0.012 + 0.048 * round((h - 28 + k * 25 / len(rest)) / 0.048))
    return p


def pins(block):
    run = L / f"runs/{block}_asap7_1000_cg/results/asap7/{block}/base/{block}.lef"
    p = {}
    if block == "mac_tile_fp4_core": return tile(), TILE, f"by the rules of its flow files, groups at {GROUP_Y} um"
    if run.exists():
        t = run.read_text(); w, h = map(float, re.search(r"SIZE ([\d.]+) BY ([\d.]+)", t).groups())
        for n, body in re.findall(r"PIN (\S+)\n(.*?)END \1\n", t, re.S):
            if "USE POWER" in body or "USE GROUND" in body: continue
            l, a, b, c, d = re.search(r"LAYER (M\d) ;\s*RECT ([\d.-]+) ([\d.-]+) ([\d.-]+) ([\d.-]+)", body).groups()
            p[n] = (l, (float(a) + float(c)) / 2, (float(b) + float(d)) / 2)
        return p, (w, h), "layout"
    lines = (N / f"try/{block}_asap7_1000_cg/pins.txt").read_text().splitlines()
    _, w, h = lines[0].split()
    for q in lines[1:]: n, l, x, y = q.split(); p[n] = (l, float(x), float(y))
    return p, (float(w), float(h)), "trial"


def heights(tile, seg):
    """Lower edges of the four segments above the lower edge of the tile: such that the read data (M4) of each go straight into its group. The groups
    of the tile follow each other after SEG_P (flow/mac_tile_fp4_core_macros.tcl)."""
    n = len(seg) and sum(k.startswith("x_rdata") for k in seg)
    y = [Counter(round((tile[f"x_rdata[{s * n + i}]"][2] - seg[f"x_rdata[{i}]"][2]) / 0.048) for i in range(n)).most_common(1)[0][0] * 0.048 for s in range(4)]
    assert all(SEG_H < a - b < SEG_H + 4 for a, b in zip(y, y[1:])) and y[3] >= 0, y
    return y


def places(size, ys):
    """instance -> block, x, y of the lower left corner, turned over; y up from the HBM edge"""
    at, y = {}, 0.0
    at["u_end"] = ("npu_hbm_end", 0.0, y + ys[3] - GAP - size["npu_hbm_end"][1], False)
    at["tile[1].u_mac"] = ("mac_tile_fp4_core", TX, y, False)
    for s in range(4): at[f"tile[1].seg[{s}].u_act"] = ("npu_act_seg", 0.0, y + ys[s], False)
    y += TILE[1] + GAP
    for b, i in (("npu_edge_b", "u_b"), ("npu_mid_core", "u_mid"), ("npu_edge_a", "u_a")): at[i] = (b, 0.0, y, False); y += size[b][1] + GAP
    at["tile[0].u_mac"] = ("mac_tile_fp4_core", TX, y, True)
    for s in range(4): at[f"tile[0].seg[{s}].u_act"] = ("npu_act_seg", 0.0, y + TILE[1] - ys[s] - SEG_H, True)
    at["flash end"] = ("npu_flash_end", -SPINE, y + TILE[1] + GAP, False)
    return at


DEPTH = {"npu_act_seg": 425, "npu_edge_a": 337, "npu_edge_b": 451, "npu_mid_core": 519, "npu_hbm_end": 227, "mac_tile_fp4_core": 1275 - 150, "npu_flash_end": 800}     # ps from the clock pin to the tick: middle register of the layouts stored on 26 December, after their clock tree; tile and flash end assumed. Measure again after every new layout, then lay out npu_spine. The tile ticks 150 ps after the others (npu_act_seg.sdc)
def write_places(P, at):
    """flow/npu_strip_place.txt: the blocks of npu_strip; flow/npu_spine_places.txt: height of the strip and of its middle core, then one line per pin of npu_spine: <port> <um above the lower edge> <ps to the tick behind it>"""
    low = at["u_end"][2]; high = lambda i, pin: at[i][2] - low + (lambda h, y: h - y if at[i][3] else y)(P[at[i][0]][1][1], P[at[i][0]][0][pin][2])
    out = [f"height {at['flash end'][2] - GAP - low:.3f}", f"middle {at['u_mid'][2] - low:.3f} {at['u_mid'][2] - low + P['npu_mid_core'][1][1]:.3f}"]
    for t in range(2):
        for s in range(4):
            i = f"tile[{t}].seg[{s}].u_act"; out.append(f"ck_s[{4 * t + s}] {high(i, 'clk'):.3f} {DEPTH['npu_act_seg']}"); out.append(f"rn_s[{4 * t + s}] {high(i, 'rst_n'):.3f} 0")
            out += [f"grp[{8 * t + 2 * s + b}] {high(i, f'grp[{b}]'):.3f} 0" for b in (0, 1)]
        i = f"tile[{t}].u_mac"; out.append(f"ck_t[{t}] {high(i, 'clk'):.3f} {DEPTH['mac_tile_fp4_core']}")
    for x, i in (("a", "u_a"), ("b", "u_b"), ("m", "u_mid"), ("h", "u_end")):
        out.append(f"ck_{x} {high(i, 'clk'):.3f} {DEPTH[at[i][0]]}"); out.append(f"rn_{x} {high(i, 'rst_n'):.3f} 0")
    out.append(f"ck_f top {DEPTH['npu_flash_end']}"); out.append("rn_f top 0")
    out += [f"keep {high(i, 'ev_tile'):.3f}" for i in ("u_a", "u_b")]               # wires that cross the spine
    (F / "npu_spine_places.txt").write_text("\n".join(out) + "\n")
    h = at["flash end"][2] - low                                                    # with the gap below the flash end: the two abut, no wire of the level above is needed
    q = [f"# npu_strip 649.728 x {h:.3f} um, made by lay/npu/joints.py: <instance> <x> <y> <orientation>", "u_spine 0.000 0.000 R0"]
    q += [f"{re.sub(r'[][]', '?', i)} {SPINE + x:.3f} {y - low:.3f} {'MX' if turned else 'R0'}" for i, (b, x, y, turned) in at.items() if i != "flash end"]
    (F / "npu_strip_place.txt").write_text("\n".join(q) + "\n"); print(f"npu_spine_places.txt: {len(out)} lines, {out[0]}, {out[1]}")


def main():
    cells, ports = netlist(); blocks = CORES + ["mac_tile_fp4_core"]
    if (N / "try/npu_flash_end_asap7_1000_cg/pins.txt").exists(): blocks.append("npu_flash_end")
    P = {b: pins(b) for b in blocks}
    # (OpenROAD writes the places of pins with 2 nm of rounding, the pins themselves stand on the tracks)
    print("; ".join(f"{b}: {len(P[b][0])} pins ({P[b][2]})" for b in blocks))
    ys = heights(P["mac_tile_fp4_core"][0], P["npu_act_seg"][0])
    print("segments above the lower edge of the tile, um:", [round(v, 3) for v in ys], " gaps:", [round(a - b - SEG_H, 3) for a, b in zip(ys, ys[1:])])
    at = places({b: P[b][1] for b in blocks}, ys)
    if "places" in sys.argv: write_places(P, at); return
    nets, lost = defaultdict(list), defaultdict(list)
    for raw, c in cells.items():
        i = raw.replace("\\", "").strip()
        if i not in at: continue
        b, x0, y0, turned = at[i]; h = P[b][1][1]
        for port, bits in c["connections"].items():
            for k, net in enumerate(bits):
                name = port if len(bits) == 1 and port in P[b][0] else f"{port}[{k}]"
                if isinstance(net, str): continue                                   # a constant
                if name not in P[b][0]: lost[b].append(name); continue
                l, x, y = P[b][0][name]
                nets[net].append((i, name, l, x0 + x, y0 + (h - y if turned else y)))
    if "npu_flash_end" in P:
        b, x0, y0, _ = at["flash end"]
        dm = [f"{name}[{k}]" for name, n in DM for k in range(n)]
        for port, name in FLASH.items():
            for k, net in enumerate(ports[port]["bits"]):
                pin = f"{name}[{k}]" if port != "dm_o" else dm[k] if k < len(dm) else None
                if pin is None: continue
                if pin not in P[b][0]: lost[b].append(pin); continue
                l, x, y = P[b][0][pin]; nets[net].append(("flash end", pin, l, x0 + x, y0 + y))
    for b, n in lost.items(): print(f"NOT IN THE PINS OF {b}: {len(n)}: {n[:5]}")
    pair = defaultdict(list)
    for n in nets.values():
        if len(n) == 2: pair[tuple(sorted((n[0][0], n[1][0])))].append(sorted(n))
    if "npu_flash_end" in P and not any("flash end" in k for k in pair): print("NO WIRE between the flash end and the strip was found")
    for k, ws in sorted(pair.items(), key=lambda z: -len(z[1])):
        kinds = defaultdict(list)
        for a, b in ws:
            if a[2] != b[2]: kinds["change of layer"].append((0, a, b)); continue
            across = a[2] in ("M4", "M6"); off = abs(a[4] - b[4]) if across else abs(a[3] - b[3]); gap = abs(a[3] - b[3]) if across else abs(a[4] - b[4])
            kinds[f"{a[2]} straight, {gap:.3f} um" if off < 0.0045 else f"{a[2]} NOT on one track"].append((off, a, b))
        print(f"{k[0]:20} {k[1]:20} {len(ws):5} wires: " + "; ".join(f"{len(v)} {t}" for t, v in sorted(kinds.items())))
        for t, v in kinds.items():
            if "NOT" in t: w = max(v); print(f"    {t}: up to {w[0]:.3f} um, {w[1][1]} {w[1][3]:.3f} {w[1][4]:.3f} - {w[2][1]} {w[2][3]:.3f} {w[2][4]:.3f}")


if __name__ == "__main__": main()
