"""Final geometry: tile of 1.35 x 1.24 mm with the list unit, headers of 63 and 57 bits, write places, credits. Same formulas as geo.py."""
import math
M6, M7 = 11065, 10533
A_ROUTER = (4050.27 - 2238.74) / 128 / 5
A_WORD = (821.99 - 383.07) / (4 * 128)
DENS, RAM = .6, .043
def router(w, hdr, ports=5, depth=10, oq=4):
    b = w + hdr
    return (ports * b * A_ROUTER + (ports - 1) * b * (depth - 2) * A_WORD + ports * b * max(0, oq - 2) * A_WORD * (w >= 1024)) / DENS / 1e6
rm, rs = router(2048, 63), router(576, 57)
att, gen, scan = 1.2782, .0509, 128 * 180 / DENS / 1e6
heap = 16384 * 37 * RAM / 1e6 + 4000 / DENS / 1e6
nif = (2 * 2 * 64 * 64 * 16 * RAM + 25000 / DENS) / 1e6
tile = att + gen + scan + heap + nif + rm + rs
TW, TH = 1.40, 1.27
print(f"tile: attention {att} + general mode {gen} + scan rows {scan:.3f} + list unit {heap:.3f} + adapter {nif:.3f} + router 2,048 {rm:.3f} + router 576 {rs:.3f} = {tile:.3f} mm2 of {TW * TH:.3f} ({100 * tile / TW / TH:.0f} %)")
wm, ws = 2048 + 63 + 3, 576 + 57 + 3
side = 2 * (wm + ws)
print(f"wires of a link one way: {wm} and {ws}; pins of a side {side}; M7 on {TW} mm {side / TW / M7:.2f}, M6 on {TH} mm {side / TH / M6:.2f}")
ring = 2 * (1792 + 60)
near = 8 * wm + 2 * 8 * 0                                               # words of the near stack down; its requests come over the second plane
top = 8 * ring / M6 / .8
bot = (8 * wm + 2 * 2 * ws) / M6 / .8
h = 2 * (2.5 + top + 6 * TH + bot) + TH
print(f"channel above the array {top:.2f} mm, below {bot:.2f} mm, height {h:.2f} of 33 mm; array {8 * TW:.2f} mm wide")
over = 16 * ring + 8 * wm + 2 * 2 * ws
print(f"over the FP4 block {over} wires = {over / M7:.2f} mm of M7 = {over / M7 / 9.88:.2f} of 9.88 mm, {over / M7 / 11.88:.2f} of 11.88 mm")
ctrl = 11745 / DENS / 1e6 + (2 ** 7 * 4096 + 2 * 2 ** 4 * 4096) * RAM / 1e6
port = dict(controller=ctrl, read_buffer=2 ** 20 * RAM / 1e6, write_places=128 * 2048 * RAM / 1e6, queues=(512 * 48 + 4096 * 5) * RAM / 1e6 + 6000 / DENS / 1e6, routers=router(2048, 63, 3) + rs, ring_end=2 * 16 * 1792 * .86 / DENS / 1e6)
print("HBM port tile:", {k: round(v, 3) for k, v in port.items()}, "sum", round(sum(port.values()), 3), "mm2, at", TW, "mm width", round(sum(port.values()) / TW / .8, 2), "mm high at 80 %")
vec = 3 * .37 + 3 * .011185 / DENS + 3 * (1024 * 160 + 4096 * 128) * RAM / 1e6 + nif + 4 * 64 * 532 * 2 * RAM / 1e6
print(f"vector tile {vec + rm + rs:.2f} mm2 of {TW * TH:.2f}")
bridge = 64 * 8 * 633 * RAM / 1e6
print(f"bridge store {bridge:.4f} mm2")
n = 96
parts = dict(routers_in_tiles=(n + 8) * (rm + rs), routers_at_ports=32 * port["routers"], tile_adapters=n * nif, list_units=n * heap, scan_rows=n * scan, general_mode=n * gen, vector=8 * vec, port_buffers=32 * (port["read_buffer"] + port["write_places"] + port["queues"] + port["ring_end"]),
             activation_stores=2 * 37.75e6 * RAM / 1e6, choice_fifos=2 * 1024 * 368 * RAM / 1e6, bridges=4 * bridge, control=3 * .093)
s = sum(parts.values())
print({k: round(v, 2) for k, v in parts.items()})
print(f"sum {s:.1f} mm2 = {100 * s / 858:.1f} % of 858; with 6 further attention tiles {s + 6 * att:.1f} = {100 * (s + 6 * att) / 858:.1f} %")
# credits
hop, ports = 5, 16
trip = 2 * 14 * hop + 10
for places in (1, 2, 4):
    print(f"{places} places per source and port: {places * ports * 256 / trip:.1f} bytes per cycle of writes from one node, round trip {trip} cycles; store of 56 sources {56 * places * 256 / 1024:.0f} KiB per port")
print(f"8 places per source and bridge row: {8 * 64 * 4 / (2 * 14 * hop + 10):.1f} bytes per cycle over four rows; 64 places for sums per engine and vector tile: {64 * 64 / 2:.0f} ns at 2 GB/s")
print("three packets of 633 bits in the 2,000 bits of a flit:", 3 * 633, "->", 3 * 64, "GB/s per module at 1 GHz")
for f in (1000, 824):
    print(f"ring link at {f} MHz: {224 * f / 1000:.1f} GB/s")
