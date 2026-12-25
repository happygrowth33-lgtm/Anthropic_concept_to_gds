#!/usr/bin/env python3
"""Places of the macros in the cores of the NPU: writes <block>_place.txt (read by hbf_wr_cores_macros.tcl), and npu_tile_x.txt, the pins at
the weight edge of the FP4 tile, from the file in which the flow keeps them.   python3 npu_places.py [3_2_place_iop.tcl of the tile]"""
import re, sys
from pathlib import Path
F = Path(__file__).resolve().parent
U = 0.432                                       # step of macros in x and y; all numbers below count these steps


def write(block, w, h, note, lines):
    """lines: (instance pattern, x, y, orientation), lower left corner"""
    t = f"# {block} {w * U:.3f} x {h * U:.3f} um, made by npu_places.py. {note}\n"
    t += "".join(f"{n} {x * U:.3f} {y * U:.3f} {o}\n" for n, x, y, o in lines)
    (F / f"{block}_place.txt").write_text(t)
    print(f"{block}: {w * U:.3f} x {h * U:.3f} um, {len(lines)} macros")


# A stripe of M5 every 10 steps (4.32 um) with the phase of those in the FP4 tile, which starts at 567 steps (244.944 um): the stripes
# cover 1.58 .. 2.31 + 10 k. Gaps between memories repeat with a multiple of 10 steps, so each of them has one.
W = 1486                                        # 641.952 um, all cores across a strip
RES = (43, 72)                                  # 64 x 125 bits: rows of results
LANE = (44, 72)                                 # 64 x 128 bits: words from flash
BUF = (117, 192)                                # 512 x 128 bits: words from HBM
PD = (25, 64)                                   # 32 x 128 bits: down results on their way back


def results(y, o="R0"):
    """15 memories above the lanes of the tile, bits 125 c ... in column c"""
    return [(f"u_res.u_rows.m.col?{c}?.u_ram", 584 + 60 * c, y, o) for c in range(15)]


# npu_edge_a: the FIFOs of the lanes at the upper left, under the wires that bring the words; the results at the upper right, at the tile
h = 324
lines = [(f"lane?{p}?.u_f.m.col?{k}?.u_ram", 8 + 140 * p + 70 * (k // 2), h - 3 - (k % 2 + 1) * LANE[1] - 7 * (k % 2), "R0") for p in range(4) for k in range(4)]
write("npu_edge_a", W, h, "Below the FIFOs and the results: room for the 2,048 wires that go to the right.", lines + results(h - 3 - RES[1]))

# npu_edge_b: the buffer behind HBM, two rows of eight; the results above it, at the middle; the sums at the left, beside the wires that go to the right
h = 530
lines = [(f"u_fifo.m.col?{k}?.u_ram", 436 + 130 * (k // 2), 4 + (BUF[1] + 7) * (k % 2), "R0") for k in range(16)]
lines += [("u_reduce", 12, 250, "R0")] + [(f"quarter?{k}?.u_buf.m.col?0?.u_ram", 250 + 40 * (k % 2), 255 + 80 * (k // 2), "R0") for k in range(4)]
write("npu_edge_b", W, h, "At the left, below the sums: room for the 2,048 wires that go to the right.", lines + results(h - 3 - RES[1]))

# attn_group: a row has its macro in the middle, the memories of dot products 0 and 1 on the left, of 2 and 3 on the right, one above the other.
# Bank 0 and bank 1 read towards each other, so the choice between them stands in the gap.
rw, rh, mw, mh, g0, g1, g2, band = 44, 72, 210, 147, 8, 12, 10, 84
xm = g0 + rw + g1 + rw + g2
w, h = 2 * xm + mw, 8 * mh + 6 * 3 + 6 + band
xs = [(g0, "R0"), (g0 + rw + g1, "MY"), (xm + mw + g2, "R0"), (xm + mw + g2 + rw + g1, "MY")]
lines = []
for r in range(8):
    y = h - 3 - r * (mh + 3) - (band - 3 if r >= 4 else 0) - mh
    lines.append((f"*row?{r}?.u_row", xm, y, "R0"))
    lines += [(f"*row?{r}?*bank?{k}?*col?{c}?*", xs[c // 2 * 2 + k][0], y + c % 2 * (rh + 3), xs[c // 2 * 2 + k][1]) for c in range(4) for k in range(2)]
write("attn_group", w, h, "Row 0 at the top; between rows 3 and 4 the exponential units and the registers of the buses.", lines)

# where the tile has its weights and results: the cores in the middle of the strip have them at the same places
if len(sys.argv) > 1:
    pins = re.findall(r"place_pin -pin_name \{([wy])_data\[(\d+)\]\} -layer M5 -location \{([\d.]+)", Path(sys.argv[1]).read_text())
    assert len(pins) == 2048 + 1856
    (F / "npu_tile_x.txt").write_text("".join(f"{a}_data {i} {float(x) + 244.944:.3f}\n" for a, i, x in pins))
    print("npu_tile_x.txt:", len(pins), "pins")
