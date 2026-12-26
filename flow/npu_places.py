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


# A pair of M5 stripes every 10 steps (4.32 um), with the phase of those in the FP4 tile, which starts at 567 steps (244.944 um): a pair
# covers 1.78 .. 2.06 + 10 k. Gaps between memories repeat with a multiple of 10 steps, so each of them has one.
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

# npu_mid_core: staging control at the upper left, under the 2,048 wires that pass; the lanes of the activation function at the upper right,
# at the results. Below runs the chain, 1,000 wires from edge to edge, among the cells.
h = 312
lines = [("u_stage", 8, 78, "R0")] + [(f"u_gather.u_act.lane?{p}?.u_lane", 590 + 222 * p, 156, "R0") for p in range(4)]
write("npu_mid_core", W, h, "The words for HBM pass at the left on M7.", lines)

# npu_hbm_end: the words for HBM in 16 small memories below the wires that bring them; under them the store's words, its requests and the sums
lines = [(f"u_hw.ram.u_m.m.col?{k}?.u_ram", 12 + 35 * k, 80, "R0") for k in range(16)]              # 13 x 64 steps
lines += [(f"u_pd.m.col?{k}?.u_ram", 90 + 45 * k, 6, "R0") for k in range(4)]                         # 25 x 64
lines += [(f"{u}.ram.u_m.m.col?{k}?.u_ram", x + 30 * k, 20, "R0") for u, x in (("u_so", 330), ("u_rq", 410)) for k in range(2)]      # 13 x 36
write("npu_hbm_end", 564, 150, "All other cells: the registers of the words that come from HBM.", lines)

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

# attn_head: the key/value buffer in the lower part, one block of 4 x 4 memories for each quarter of a word, so that the units change their
# places only within a block; the largest result memories at the upper right, at the edge where the sums leave. Above: all logic.
w, h, kx, ky = 660, 405, 40, 56                 # memories 31 x 52 and 38 x 68 steps
lines = [(f"g_kq?{q}?.g_kb?{i}?.u_m.m.col?0?.u_ram", 14 + 160 * q + kx * (i % 4), 36 + ky * (i // 4), "R0") for q in range(4) for i in range(16)]
lines += [(f"g_yport?{i}?.u_f.m.col?0?.u_ram", 560 + 48 * i, 330, "R0") for i in range(2)] + [("u_of.m.col?0?.u_ram", 514, 346, "R0")]
write("attn_head", w, h, "Bits of a word enter at the bottom, below their quarter.", lines)

# npu_disp: the two large lists left and right, their read pins towards the logic between them; the small lists above and below it.
w, h = 640, 384                                 # memories 228 x 368, 28 x 44, 31 x 52 and 28 x 48 steps
lines = [("bank?0?.u_e.m.col?0?.u_ram", 8, 8, "R0"), ("bank?1?.u_e.m.col?0?.u_ram", 404, 8, "MY"), ("u_rows.m.col?0?.u_ram", 354, 4, "R0")]
lines += [(f"bank?{b}?.u_t.m.col?0?.u_ram", 258 + 48 * b, 4, "R0") for b in range(2)] + [(f"bank?{b}?.u_m.m.col?0?.u_ram", 268 + 68 * b, 328, "R0") for b in range(2)]
write("npu_disp", w, h, "The chain leaves at the right, at the heights of npu_mid_core.", lines)

# norm_rope_unit: gains at the left, the buffer of the vectors above each other at the right, all read pins towards the logic between them
w, h = 660, 552                                 # memories 333 x 536, 132 x 212, 13 x 36 and 41 x 68 steps
lines = [("u_gain.m.col?0?.u_ram", 8, 8, "R0")] + [(f"u_buf.m.col?{c}?.u_ram", w - 8 - 132, 8 + 220 * c, "MY") for c in range(2)]
lines += [("u_ang.m.col?0?.u_ram", w - 8 - 41, 476, "MY"), ("u_freq.m.col?0?.u_ram", w - 8 - 41 - 40, 508, "MY")]
write("norm_rope_unit", w, h, "Numbers enter at the top and leave at the bottom.", lines)

# npu_flash_end (level 3): from the flash edge down adapter, link end, lanes, band. 12 steps at the left for the clock; the lanes leave no room between
# them for a row of cells.
x0, y = 12, 200
lines = [(f"*lane?{p}?.u_lane", x0 + 8 + 370 * p, y, "R0") for p in range(4)]; y += 2364 + 3
lines += [("u_link", x0, y, "R0")]; y += 320 + 25
lines += [("u_adapter", x0 + 239, y, "R0")]; y += 200 + 5
write("npu_flash_end", 1500, y, "Beside the adapter: npu_link_csr.", lines)

# hbm_ctrl_ram: write buffer (32 x 61x100) on the left (PHY read side), return buffers rb and kb (32 each x 13x64) on the right (NPU read side).
hbm_lines = []
for i in range(32):
    lane, col = divmod(i, 16)
    c, r = divmod(i, 8)
    hbm_lines.append((f"g_lane?{lane}?.u_wb.m.col?{col}?.u_ram", 10 + 75 * c, 10 + 115 * r, "MY"))
for i in range(32):
    lane, col = divmod(i, 16)
    c, r = divmod(i, 8)
    hbm_lines.append((f"g_lane?{lane}?.u_rb.m.col?{col}?.u_ram", 580 + 35 * c, 10 + 74 * r, "R0"))
for i in range(32):
    lane, col = divmod(i, 16)
    c, r = divmod(i, 8)
    hbm_lines.append((f"g_lane?{lane}?.u_kb.m.col?{col}?.u_ram", 580 + 35 * c, 650 + 74 * r, "R0"))
write("hbm_ctrl_ram", 800, 1300, "PHY on the left, NPU ring and port K on the right, cfg/stat and clock on top.", hbm_lines)

# router_unit: bias memories and table on the left, next/gate token-list memories on the right, logic channel in the middle.
router_lines = [
    ("u_bias.m.col?0?.u_ram", 10, 10, "R0"),
    ("u_bias.m.col?1?.u_ram", 10, 90, "R0"),
    ("u_table.m.col?0?.u_ram", 10, 180, "R0"),
    ("u_next.m.col?0?.u_ram", 421, 10, "MY"),
    ("u_gate.m.col?0?.u_ram", 399, 250, "MY"),
]
write("router_unit", 576, 528, "Logits on top, bias loading on the left, token lists below.", router_lines)

# where the tile has its weights and results: the cores in the middle of the strip have them at the same places
if len(sys.argv) > 1:
    pins = re.findall(r"place_pin -pin_name \{([wy])_data\[(\d+)\]\} -layer M5 -location \{([\d.]+)", Path(sys.argv[1]).read_text())
    assert len(pins) == 2048 + 1856
    (F / "npu_tile_x.txt").write_text("".join(f"{a}_data {i} {float(x) + 244.944:.3f}\n" for a, i, x in pins))
    print("npu_tile_x.txt:", len(pins), "pins")
