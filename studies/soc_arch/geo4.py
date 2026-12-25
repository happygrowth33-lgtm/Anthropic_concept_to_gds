"""Tiles, wires and the height of the die with the port cut in two: node at the array, end at the HBM PHY (near stack: 20 mm apart). Formulas of geo2.py and geo3.py."""
from geo2 import router, DENS, RAM, M6, M7, TW, TH
HM, HS = 68, 58
rm, rs = router(2048, HM), router(576, HS)
att, gen, scan = 1.2782, .0509, 128 * 180 / DENS / 1e6
lst = 16384 * 37 * RAM / 1e6 + 4000 / DENS / 1e6
nif = ((2 * 2 * 128 * 64 * 16 + 128 * 2048 + 64 * 83 + 4 * 512) * RAM + 25000 / DENS) / 1e6
tile = att + gen + scan + lst + nif + rm + rs
print(f"attention tile {tile:.3f} mm2 of {TW * TH:.3f} = {100 * tile / TW / TH:.0f} %: attention {att}, general mode {gen}, scan rows {scan:.3f}, list unit {lst:.3f}, adapter {nif:.3f}, routers {rm:.3f} + {rs:.3f}")
wm, ws = 2048 + HM + 3, 576 + HS + 3
side = 2 * (wm + ws)
print(f"link one way {wm} and {ws} wires; pins of a side {side}; M7 {side / TW / M7:.2f}, M6 {side / TH / M6:.2f}")
ring = 2 * (1792 + 60)
up, down = 256 + 27 + 8, 2048 + 6 + 8                                   # near link: writes and requests up, words down
top, bot = 8 * ring / M6 / .8, 8 * (up + down) / M6 / .8
h = 2 * (2.5 + top + 6 * TH + bot) + TH
print(f"ring link {ring} wires, near link {up} up {down} down; channel above {top:.2f} mm, below {bot:.2f} mm; height {h:.2f} of 33")
for beats in (1536, 1792):
    r = 2 * (beats + 60); t = 8 * r / M6 / .8
    print(f"   ring of {beats} bits: channel above {t:.2f}, height {2 * (2.5 + t + 6 * TH + bot) + TH:.2f}, {beats / 8} GB/s at 1 GHz, {beats / 8 * .824:.1f} at 824 MHz")
over = 16 * ring + 8 * (up + down)
print(f"over the FP4 block {over} wires = {over / M7:.2f} mm of M7 = {100 * over / M7 / 11.88:.0f} % of 11.88 mm, {100 * over / M7 / 9.88:.0f} % of 9.88 mm")
ctrl = 11745 / DENS / 1e6 + (2 ** 7 * 4096 + 2 * 2 ** 4 * 4096) * RAM / 1e6
def node(p):
    return dict(read_buffer=2 ** 20 * RAM / 1e6, scratch=2 ** 22 * RAM / 1e6, write_places=160 * 2048 * RAM / 1e6, queues=(512 * 102 + 16384 * 7 + 14 * 2048) * RAM / 1e6 + 9000 / DENS / 1e6, routers=router(2048, HM, 5 if p else 2) + router(576, HS, 5 if p else 4))
end = dict(controller=ctrl, ring_end=2 * 16 * 1792 * .86 / DENS / 1e6, link=(16 * (up + down) * .86) / DENS / 1e6)
for n, d in (("near node", node(1)), ("far node", node(0)), ("end", end)):
    a = sum(d.values()); print(n, {k: round(v, 3) for k, v in d.items()}, f"{a:.3f} mm2 = {a / TW / .8:.2f} mm at 1.4 mm width and 80 %")
vec = 3 * .37 + 3 * .011185 / DENS + 3 * (1024 * 160 + 4096 * 128) * RAM / 1e6 + nif + 64 * 2048 * RAM / 1e6 + rm + rs
bridge = (768 + 64) * 2116 * RAM / 1e6 + 128 * 634 * RAM / 1e6 + (2 * 2128 * 8 * .1 * 5 + 20000) / DENS / 1e6
n = 96
parts = dict(routers_tiles=n * (rm + rs), adapters=n * nif, list_units=n * lst, scan=n * scan, general=n * gen, vector=8 * vec, nodes=16 * (sum(node(1).values()) + sum(node(0).values())), ends=32 * (end["ring_end"] + end["link"]), activation_stores=2 * 37.75e6 * RAM / 1e6, choices=2 * 1024 * 368 * RAM / 1e6, bridge=bridge, control=.093)
s = sum(parts.values())
print({k: round(v, 2) for k, v in parts.items()}, f"vector tile {vec:.2f}")
print(f"new per die {s:.1f} mm2 = {100 * s / 858:.1f} % of 858; with 6 more attention tiles (90 to 96) {s + 6 * att:.1f} = {100 * (s + 6 * att) / 858:.1f} %")
