"""Areas and wires of the brief (formulas of geo2.py): scratch RAM at the ports, 160 write places, five-way routers in the port rows next to the middle, bridge with places for every write under way, one controller per die."""
from geo2 import router, DENS, RAM, M6, M7, TW, TH
HM, HS = 64, 58
rm, rs = router(2048, HM), router(576, HS)
att, gen, scan = 1.2782, .0509, 128 * 180 / DENS / 1e6
lst = 16384 * 37 * RAM / 1e6 + 4000 / DENS / 1e6
bits = dict(tile_out=2 * 2 * 64 * 64 * 16, operand_fifo=128 * 2048, request_table=64 * 83, records=4 * 512)
nif = (sum(bits.values()) * RAM + 25000 / DENS) / 1e6
tile = att + gen + scan + lst + nif + rm + rs
print(f"tile {tile:.3f} mm2 of {TW * TH:.3f} = {100 * tile / TW / TH:.0f} %: attention {att}, general mode {gen}, scan {scan:.3f}, list unit {lst:.3f}, adapter {nif:.3f}, routers {rm:.3f} + {rs:.3f}")
wm, ws = 2048 + HM + 3, 576 + HS + 3
side = 2 * (wm + ws)
print(f"link one way {wm} and {ws} wires, pins of a side {side}, M7 {side / TW / M7:.2f}, M6 {side / TH / M6:.2f}")
ctrl = 11745 / DENS / 1e6 + (2 ** 7 * 4096 + 2 * 2 ** 4 * 4096) * RAM / 1e6
def port(p):
    return dict(controller=ctrl, read_buffer=2 ** 20 * RAM / 1e6, scratch=2 ** 22 * RAM / 1e6, write_places=160 * 2048 * RAM / 1e6, queues=(512 * 64 + 4096 * 7) * RAM / 1e6 + 6000 / DENS / 1e6, routers=router(2048, HM, p) + router(576, HS, 5 if p == 5 else 4), ring_end=2 * 16 * 1792 * .86 / DENS / 1e6)
near, far = port(5), port(2)
print("near port tile", {k: round(v, 3) for k, v in near.items()}, round(sum(near.values()), 3), "| far", round(sum(far.values()), 3), "routers", round(far["routers"], 3))
vec = 3 * .37 + 3 * .011185 / DENS + 3 * (1024 * 160 + 4096 * 128) * RAM / 1e6 + nif + 64 * 2048 * RAM / 1e6
print(f"vector tile {vec + rm + rs:.2f} of {TW * TH:.2f}")
bridge = (768 + 64) * 2112 * RAM / 1e6 + 128 * 634 * RAM / 1e6 + (2 * 2128 * 8 * .1 * 5 + 20000) / DENS / 1e6
n = 96
parts = dict(routers_tiles=(n + 8) * (rm + rs), adapters=n * nif, list_units=n * lst, scan=n * scan, general=n * gen, vector=8 * vec, ports=16 * (sum(near.values()) + sum(far.values())) - 32 * 0, activation_stores=2 * 37.75e6 * RAM / 1e6, choices=2 * 1024 * 368 * RAM / 1e6, bridge=bridge, control=.093)
s = sum(parts.values())
print({k: round(v, 2) for k, v in parts.items()})
print("of the ports: routers", round(16 * (near["routers"] + far["routers"]), 2), "scratch", round(32 * near["scratch"], 2))
print(f"new per die {s:.1f} mm2 = {100 * s / 858:.1f} %; with 6 further attention tiles {s + 6 * att:.1f} = {100 * (s + 6 * att) / 858:.1f} %; bridge {bridge:.3f}")
print("gear box: packet", 2048 + HM + 1, "->", 133 * 16, "bits;", 2000 / 2128 * .98 * 256, "GB/s; second plane", 3 * (576 + HS + 1), "of 2000 bits per flit,", 192 * .98)
