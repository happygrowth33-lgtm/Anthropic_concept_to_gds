#!/usr/bin/env python3
"""Floor plan of hbf_rd_core (430.272 x 1,900.8 um, level 2): writes flow/hbf_rd_core_place.txt, checks it and draws it.
  python3 read/place.py [picture.png]
From the bottom: registers of nq_data, 4 decoders, band F (fills, the sending part of the senses), the field of page
buffers (8 rows of 4 columns: groups 2, 3 below its middle, 0, 1 above; between the halves the registers of the long ways),
4 directories, band T (crossbar, look-ups), 4 ports, their memories. Columns of 105.84 um at a pitch of 107.568, as the
ports stand under the AXI windows of the strip. Checks: grid of 0.432, 1.08 um between macros, and for every piece of a
row of cells between macros a pair of M5 power stripes (flow/pdn.tcl with M5_OFFSET of flow/hbf_rd_core.mk)."""
import re, sys
from pathlib import Path
LAY = Path(__file__).resolve().parents[1]
W, H = 430.272, 1900.8
G = 0.432
X0 = [0.864 + 107.568 * c for c in range(4)]
USE = {"hbf_rd_port": "_PL_LG7XD2_cg_hard", "hbf_rd_dir": "_PL_LG7NP_Q0LAT_Q0_cg_hard", "hbf_ecc_dec": "_dec_"}   # the runs of the macros (dec's own)


def size(m):
    for f in [LAY / f"read/rams/{m}.lef", *sorted(LAY.glob(f"runs/{m}_asap7_*{USE.get(m, '')}/results/asap7/{m}/base/{m}.lef"))]:
        if f.exists():
            return [float(v) for v in re.search(r"SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", f.read_text()).groups()]
    return {"hbf_rd_port": (105.84, 86.4), "hbf_rd_dir": (86.4, 86.4), "hbf_ecc_dec": (105.84, 237.6)}[m]


# heights of the bands between the rows of macros (multiples of 0.432)
BOT, BAND_F, MID, FIELD_DIR, BAND_T, PORT_MEM, MEM_GAP, ROW_GAP = 10.8, 17.28, 8.64, 2.16, 17.28, 4.32, 1.296, 1.296
rows = []                                       # (pattern, kind, x, y, orientation)
y = BOT
# decoders: core-die channel 0 on the left, 1 on the right, as their pins nq_data (outline 105.84 x 237.6 as planned with
# main and dec, 08:28; dec may make it lower)
for c in range(4):
    rows.append((f"cd?{c // 2}?.dec?{c % 2}?.u_dec", "hbf_ecc_dec", X0[c], y, "R0"))
y += size("hbf_ecc_dec")[1] + BAND_F
RAM_H = size("ram2p_2048x129")[1]
for i, gh in enumerate([(3, 1), (3, 0), (2, 1), (2, 0), None, (1, 1), (1, 0), (0, 1), (0, 0)]):
    if gh is None:
        y += MID
        continue
    g, h = gh
    for q in range(4):
        rows.append((f"grp?{g}?.half?{h}?.u_buf.m.col?{q}?.u_ram", "ram2p_2048x129", X0[q] + 1.728, y, "R0"))    # 1.51 um for cells at both edges: a strong repeater needs 1.40
    y += RAM_H + (ROW_GAP if i not in (3, 8) else 0)
y += FIELD_DIR
for g in range(4):
    rows.append((f"grp?{g}?.u_dir", "hbf_rd_dir", X0[g] + 9.504, y, "R0"))
y += size("hbf_rd_dir")[1] + BAND_T
for p in range(4):
    rows.append((f"port?{p}?.u_port", "hbf_rd_port", X0[p], y, "R0"))
y += size("hbf_rd_port")[1] + PORT_MEM
# per port: the list memory, and the two memories of the IDs one above the other; their write pins on the right (MY), so that
# the channel between list and IDs (6.9 um) gets the read pins of both, the one to the next column (8.6 um) their writes
for p in range(4):
    rows.append((f"port?{p}?.u_list.m.col?0?.u_ram", "ram2p_4096x27", X0[p] + 1.728, y, "R0"))
    xi = X0[p] + 1.728 + size("ram2p_4096x27")[0] + 6.912
    rows.append((f"port?{p}?.u_id_ar.m.col?0?.u_ram", "ram2p_512x32m", xi, y, "MY"))
    rows.append((f"port?{p}?.u_id_r.m.col?0?.u_ram", "ram2p_512x32m", xi, y + size("ram2p_512x32m")[1] + MEM_GAP, "MY"))

R, bad = [], 0
for n, k, x, y0, o in rows:
    a, b = size(k)
    x, y0 = round(round(x / G) * G, 3), round(round(y0 / G) * G, 3)
    R.append((n, k, x, y0, a, b, o))
    if x < 0.54 or y0 < 0.54 or x + a > W - 0.54 + 1e-6 or y0 + b > H - 0.54 + 1e-6:
        print("outside:", n, x, y0, round(x + a, 3), round(y0 + b, 3)); bad += 1
for i, p in enumerate(R):
    for q in R[:i]:
        dx = max(p[2] - q[2] - q[4], q[2] - p[2] - p[4]); dy = max(p[3] - q[3] - q[5], q[3] - p[3] - p[5])
        if max(dx, dy) < 1.08 - 1e-6: print(f"too close: {p[0]} {q[0]}  dx {dx:.3f} dy {dy:.3f}"); bad += 1
HALO, HALO_Y, NARROW, PITCH, FIRST, PAIR, seen = 0.54, 0.54, 0.9, 2.688, 0.54 + 0.336 - 0.012, 0.12, set()
for i in range(int((H - 1.08) / 0.27)):
    y0 = 0.54 + 0.27 * i; y1 = y0 + 0.27; x = 0.54
    cuts = sorted((r[2] - HALO, r[2] + r[4] + HALO) for r in R if r[3] - HALO_Y < y1 - 1e-6 and r[3] + r[5] + HALO_Y > y0 + 1e-6)
    for l, r in [*cuts, (W - 0.54, W)]:
        if l - x > NARROW:                      # narrower pieces are taken out by flow/narrow_rows.tcl
            k = int((x + 0.03 - FIRST) // PITCH) + 1; first = FIRST + PITCH * max(0, k)
            if first + PAIR > l - 0.03 and (round(x, 3), round(l, 3)) not in seen:
                seen.add((round(x, 3), round(l, 3))); print(f"no power for the cells between x {x:.3f} and {l:.3f}, first at y {y0:.2f}"); bad += 1
        x = max(x, r)
top = max(r[3] + r[5] for r in R)
area = sum(r[4] * r[5] for r in R)
print(f"hbf_rd_core: {len(R)} macros, {area:.0f} of {W * H:.0f} um2 ({100 * area / W / H:.0f} %), top of the last row at {top:.3f}, {bad} faults")
out = ["# hbf_rd_core 430.272 x 1,900.8: written by read/place.py (see there why), um from the lower left corner"]
out += [f"{n:44s} {x:9.3f} {y0:9.3f} {o}" for n, k, x, y0, a, b, o in R]
(LAY / "flow/hbf_rd_core_place.txt").write_text("\n".join(out) + "\n")
if len(sys.argv) > 1:
    from PIL import Image, ImageDraw
    s = 0.5                                     # pixels per um
    img = Image.new("RGB", (int(W * s) + 2, int(H * s) + 2), "white"); d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W * s, H * s], outline="black")
    col = {"hbf_ecc_dec": "#f4c7a1", "hbf_rd_dir": "#b7d7a8", "hbf_rd_port": "#a4c2f4", "ram2p_2048x129": "#d9d2e9"}
    for n, k, x, y0, a, b, o in R:
        d.rectangle([x * s, (H - y0 - b) * s, (x + a) * s, (H - y0) * s], fill=col.get(k, "#eeeeee"), outline="#444444")
        wx = x if o in ("R0", "MX") else x + a       # edge with the write pins of a memory
        if k.startswith("ram2p"): d.line([wx * s, (H - y0 - b) * s, wx * s, (H - y0) * s], fill="#cc3333", width=2)
        d.text((x * s + 2, (H - y0 - b) * s + 2), n.split(".")[0].replace("?", "") + ("" if "u_ram" not in n else "." + n.split(".")[1].replace("?", "")), fill="black")
    d.ellipse([W * s - 4, (H - 980.6) * s - 4, W * s + 1, (H - 980.6) * s + 4], fill="red")    # clock pin
    img.save(sys.argv[1])
sys.exit(bad > 0)
