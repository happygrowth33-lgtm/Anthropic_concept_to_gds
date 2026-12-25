#!/usr/bin/env python3
"""Checks and draws the macro placement of a level-2 core before it is run: place.py <block> <width> <height> [picture.svg]
flow/<block>_place.txt against the outlines in rams/*.lef and in the .lef of our own macros. Instances are named after their memory by the table below."""
import re, sys
from pathlib import Path
LAY = Path(__file__).resolve().parents[2] / "lay"; b, W, H = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
KIND = {"u_map": "ram2p_4096x31", "u_mpl": "ram2p_4096x26", "u_fl.": "ram2p_4096x3", "u_ueb": "ram2p_4096x3", "u_plr": "ram2p_128x37", "u_pst.u_main": "ram2p_4096x21",
        "u_pst.u_extra": "ram2p_512x21", "u_rdc.u_main": "ram2p_4096x20", "u_rdc.u_extra": "ram2p_512x20", "u_data": "ram2p_2048x128", "u_la": "ram2p_4096x11",
        "u_who": "ram2p_1024x16", "u_st": "ram2p_1024x9", "u_un": "ram2p_1024x10", "u_idn": "ram2p_1024x10", "u_free": "ram2p_1024x10", "u_claim": "ram2p_64x74",
        "u_there": "ram2p_64x64m", "u_flist": "ram2p_256x14", "u_time": "ram2p_64x32", "u_first": "ram2p_64x10", "u_info": "ram2p_256x29",
        "u_ld": "hbf_wr_ld", "u_dir": "hbf_wr_dir", "u_pln": "hbf_wr_pln"}
def size(m):
    f = LAY / f"rams/{m}.lef"
    if not f.exists(): f = next(LAY.glob(f"runs/{m}_asap7_*_hard/results/asap7/{m}/base/{m}.lef"), None)
    if f is None:                                   # not laid out yet: the outline that go.py asks for
        sys.path.insert(0, str(LAY / "write")); import go; return [float(v) for v in go.MACROS[m][0].split()]
    return [float(v) for v in re.search(r"SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", f.read_text()).groups()]
R, bad, area = [], 0, 0
for l in (LAY / f"flow/{b}_place.txt").read_text().splitlines():
    w = l.split("#")[0].split()
    if len(w) != 4: continue
    k = [v for n, v in KIND.items() if n in w[0]]; assert len(k) == 1, w
    x, y = float(w[1]), float(w[2]); a, c = size(k[0]); R.append((w[0], x, y, a, c, w[3])); area += a * c
    for v in (x, y):
        if abs(v / 0.432 - round(v / 0.432)) > 1e-6: print("not on the grid of 0.432:", w); bad += 1
    if x < 0.54 or y < 0.54 or x + a > W - 0.54 or y + c > H - 0.54: print("outside:", w, x + a, y + c); bad += 1
for i, p in enumerate(R):
    for q in R[:i]:
        dx = max(p[1] - q[1] - q[3], q[1] - p[1] - p[3]); dy = max(p[2] - q[2] - q[4], q[2] - p[2] - p[4])
        if max(dx, dy) < 1.08: print(f"too close: {p[0]} {q[0]}  dx {dx:.3f} dy {dy:.3f}"); bad += 1
# every piece of a row of cells, 0.54 um away from the macros, needs a pair of M5 stripes (VDD, VSS) for its rails: pitch and offset of hbf_wr_cores_pdn.tcl
HALO, PITCH, FIRST, PAIR, seen = 0.54, 2.16, 0.54 + 0.432 - 0.012, 0.120, set()
for i in range(int((H - 1.08) / 0.27)):
    y0 = 0.54 + 0.27 * i; y1 = y0 + 0.27; x = 0.54
    cuts = sorted((r[1] - HALO, r[1] + r[3] + HALO) for r in R if r[2] - HALO < y1 - 1e-6 and r[2] + r[4] + HALO > y0 + 1e-6)
    for l, r in [*cuts, (W - 0.54, W)]:
        if l - x > 0.3:
            k = int((x + 0.03 - FIRST) // PITCH) + 1; first = FIRST + PITCH * max(0, k)
            if first + PAIR > l - 0.03 and (round(x, 3), round(l, 3)) not in seen:
                seen.add((round(x, 3), round(l, 3))); print(f"no power for the cells between x {x:.3f} and {l:.3f}, first at y {y0:.2f}"); bad += 1
        x = max(x, r)
print(f"{b}: {len(R)} macros, {area:.0f} um2 of {W * H:.0f} ({100 * area / W / H:.0f} %), {bad} faults")
if len(sys.argv) > 4:
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W * 2.5}" height="{H * 2.5}"><rect width="{W}" height="{H}" fill="#fff" stroke="#000" stroke-width="0.5"/>']
    for n, x, y, a, c, o in R:
        s.append(f'<rect x="{x}" y="{H - y - c}" width="{a}" height="{c}" fill="#cde" stroke="#456" stroke-width="0.3"/><text x="{x + a / 2}" y="{H - y - c / 2}" font-size="4" text-anchor="middle">{n.replace("ch?", "").replace(".*", "")} {o}</text>')
        wx = x if o in ("R0", "MX") else x + a; s.append(f'<line x1="{wx}" x2="{wx}" y1="{H - y - c}" y2="{H - y}" stroke="#c33" stroke-width="0.8"/>')
    Path(sys.argv[4]).write_text("\n".join(s) + "</svg>\n")
sys.exit(bad > 0)
