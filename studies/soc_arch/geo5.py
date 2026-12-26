"""Areas, wires and places with 64 attention tiles per die (4 rows of 8 in a half), without scratch RAM. Formulas and densities of geo2.py; outlines and wire counts of lay/plan/npu_die.py (read, not changed).
Cells and RAM in mm2; what a block needs on the die = that / 0.65 (filling of the layout flow)."""
import contextlib, io, json
from pathlib import Path
with contextlib.redirect_stdout(io.StringIO()): from geo2 import router, DENS, RAM, M6, M7
P = json.loads((Path(__file__).resolve().parents[2] / "flow/plan/npu_die.json").read_text())
FILL, HM, HS = .65, 68, 58
rm, rs = router(2048, HM), router(576, HS)
gen, scan = .0509, 128 * 180 / DENS / 1e6
lst = 16384 * 37 * RAM / 1e6 + 4000 / DENS / 1e6
nif = ((2 * 2 * 128 * 64 * 16 + 128 * 2048 + 64 * 88 + 4 * 512) * RAM + 25000 / DENS) / 1e6
print(f"attention tile beside the rows: general {gen}, scan {scan:.3f}, list {lst:.3f}, adapter {nif:.3f}, routers {rm:.3f} + {rs:.3f} = {gen + scan + lst + nif + rm + rs:.3f} mm2")
print([x for x in P["checks"] if "attention tile" in x])
wm, ws = 2048 + HM + 3, 576 + HS + 3; side = 2 * (wm + ws)
TX, TY = 1.27, 2.15                                                     # tile: along mesh x, along mesh y
print(f"pins of a side {side}; to the neighbours in y {TX} mm of M6: {side / TX / M6:.2f}; to the neighbours in x {TY} mm of M7: {side / TY / M7:.2f}")
ring, up, down = 2 * (1792 + 60), 512 + 8 + 27 + 8, 1792 + 8 + 8       # near link: writes, requests, credits and clock; words in beats of 1,792 bits
def node(p):
    return dict(read_buffer=2 ** 20 * RAM / 1e6, write_places=128 * 2048 * RAM / 1e6, collectors=70 * 2048 * RAM / 1e6, group_counters=32768 * 7 * RAM / 1e6, requests=512 * 102 * RAM / 1e6, logic=9000 / DENS / 1e6, routers=router(2048, HM, 5 if p else 2) + router(576, HS, 5 if p else 4))
ctrl = 11745 / DENS / 1e6 + (2 ** 7 * 4096 + 2 * 2 ** 4 * 4096) * RAM / 1e6
end = dict(controller=ctrl, ring_end=2 * 16 * 1792 * .86 / DENS / 1e6 + 64 * (1852 + 2048) * RAM / 1e6, link=(16 * (up + down) * .86) / DENS / 1e6 + (32 * 2080 + 64 * 2054) * RAM / 1e6)   # 64 beats and 32 words cover the long ways, 64 words take the bursts of the reads (under_way.py)
for n, d in (("near node", node(1)), ("far node", node(0)), ("end at the PHY", end)):
    a = sum(d.values()); print(f"{n}: {a:.3f} mm2 = {a / FILL / TX:.2f} mm deep at {TX} mm width and 65 % |", {k: round(v, 3) for k, v in d.items()})
vec = 3 * .37 + 3 * .011185 / DENS + 3 * (1024 * 160 + 4096 * 128) * RAM / 1e6 + nif + 64 * 2048 * RAM / 1e6 + rm + rs
print(f"vector tile {vec:.2f} mm2 = {vec / FILL / TX:.2f} mm deep at {TX} mm width")
bridge = (640 + 64) * 2116 * RAM / 1e6 + 128 * 634 * RAM / 1e6 + (2 * 2128 * 8 * .1 * 5 + 20000) / DENS / 1e6
chan = 32 * (2 * 16 * 8192 * RAM / 1e6 + 4000 / DENS / 1e6)
n = 64
parts = dict(routers_of_tiles=n * (rm + rs), port_nodes=16 * (sum(node(1).values()) + sum(node(0).values())), vector_tiles=8 * vec, adapters=n * nif, activation_stores=2 * 37.75e6 * RAM / 1e6, general=n * gen, ends=32 * (end["ring_end"] + end["link"]), scan=n * scan, lists=n * lst, channel_heads=chan, choices=2 * 1024 * 368 * RAM / 1e6, bridge=bridge, control=.093)
s = sum(parts.values())
print({k: round(v, 2) for k, v in parts.items()}); print(f"new per die {s:.1f} mm2 of cells and RAM = {100 * s / 858:.1f} % of 858 mm2; on the die at 65 % filled {s / FILL:.0f} mm2 = {100 * s / FILL / 858:.1f} %")
# width of the die along mesh y: PHY, wire channel of the far ports, 4 rows, channel of the near ports, vector tiles, and the mirror image
TR = 14043 + 10533                                                      # M5 + M7 tracks a mm
far, near = 8 * ring, 8 * (up + down) + 2 * (576 + 58)
for f, nr in ((2.8, 2.1), (2.8, 1.5), (2.5, 1.5)):
    mid = 33 - 2 * (2.5 + f + 4 * TY + nr)
    print(f"channel of the far ports {f} mm: {100 * far / TR / f:.0f} % of its tracks; near ports {nr} mm: {100 * near / TR / nr:.0f} %; left for the vector tiles {mid:.2f} mm: {100 * vec / (mid * TX):.0f} % filled")
print("RAM saved without scratch RAM:", round(2 ** 22 * 32 * RAM / 1e6, 1), "mm2; read buffers of the down store", round(32 * 16 * 8192 * RAM / 1e6, 2), "mm2; collectors", round(32 * 70 * 2048 * RAM / 1e6, 2), "instead of", round(32 * 14 * 2048 * RAM / 1e6, 2), "; group counters", round(32 * 32768 * 7 * RAM / 1e6, 2), "instead of", round(32 * 16384 * 7 * RAM / 1e6, 2))
