#!/usr/bin/env python3
"""Places the 57 memories of hbf_link_dev and checks them: writes flow/hbf_link_dev_place.txt; argument: a picture (.svg).

From the top edge (FDI) to the bottom edge (AXI): registers of the flits; the 16 lanes of write data, each under its bytes; 100 um for the
unpacking; the 16 ring memories of the requests; 100 um for the packing; at the pins of every port the FIFOs of its channels. The two
bands are that high because of their horizontal wires: 1,900 and 1,300 per cross-section, M4 and M6 hold 26 per um.
Write port of a memory at its left edge, read port at its right one."""
import os
import re, sys
from pathlib import Path
LAY = Path(os.environ["S"]) / "lay"; W, H, G = 627.264, 293.76, 0.432
def g(v): return round(round(v / G) * G, 3)
R = []                                              # instance, memory, x, y
for i in range(16):
    R.append((f"u_rx.u_w.lane?{i}?.u_fifo.*", "64x121", g(6.05 + 25.92 * i + (12.96 if i > 7 else 0)), g(238.9)))
    R.append((f"u_rx.u_q.ring?{i}?.u_fifo.*", "32x70", g(88.1 + 17.28 * i), g(114.0)))
R.append(("u_rx.u_w.u_rec.*", "64x20", g(214.3), g(216)))
for p in range(4):
    R.append((f"u_rx.u_q.port?{p}?.u_ar.*", "64x67", g(4.3 + 107.568 * p), g(9.5)))
    R.append((f"u_rx.u_q.port?{p}?.u_aw.*", "64x67", g(434.6 + 47.52 * p), g(47.5)))
    for j in range(4): R.append((f"u_rx.u_w.port?{p}?.u_fifo.*col?{j}?*", "16x128", g(435.9 + 47.52 * p + 11.664 * j), g(9.5)))

bad, box = 0, []
for n, m, x, y in R:
    a, b = map(float, re.search(r"SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", (LAY / f"link/rams/ram2p_{m}.lef").read_text()).groups())
    if x < 0.54 or y < 0.54 or x + a > W - 0.54 or y + b > H - 0.54: print("outside:", n); bad += 1
    for o in box:
        if max(x - o[0] - o[2], o[0] - x - a, y - o[1] - o[3], o[1] - y - b) < 1.08: print("too close:", n, o); bad += 1
    box.append((x, y, a, b))
# every piece of a row of cells, 0.54 um away from the memories, needs a pair of M5 stripes (hbf_wr_cores_pdn.tcl: pitch 2.16, the first one
# from 0.96 to 1.08)
for i in range(int((H - 1.08) / 0.27)):
    y0 = 0.54 + 0.27 * i; x = 0.54
    for l, r in sorted((o[0] - 0.54, o[0] + o[2] + 0.54) for o in box if o[1] - 0.54 < y0 + 0.27 - 1e-6 and o[1] + o[3] + 0.54 > y0 + 1e-6) + [(W - 0.54, W)]:
        first = 0.96 + 2.16 * max(0, int((x + 0.03 - 0.96) // 2.16) + 1)
        if l - x > 0.3 and first + 0.12 > l - 0.03: print(f"no power between x {x:.3f} and {l:.3f} at y {y0:.2f}"); bad += 1
        x = max(x, r)
(LAY / "flow/hbf_link_dev_place.txt").write_text(f"# made by lay/link/place.py: {len(R)} memories, {W} x {H} um\n" + "".join(f"{n:42} {x:8.3f} {y:8.3f} R0\n" for n, m, x, y in R))
print(f"{len(R)} memories, {sum(a * b for _, _, a, b in box):.0f} um2, {bad} faults")
if len(sys.argv) > 1:
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W * 2}"><rect width="{W}" height="{H}" fill="#fff" stroke="#000"/>']
    for (n, m, x, y), (_, _, a, b) in zip(R, box): s.append(f'<rect x="{x}" y="{H - y - b}" width="{a}" height="{b}" fill="#cde" stroke="#456" stroke-width="0.3"/><text x="{x + a / 2}" y="{H - y - b / 2}" font-size="3" text-anchor="middle">{m}</text>')
    Path(sys.argv[1]).write_text("\n".join(s) + "</svg>\n")
sys.exit(bad > 0)
