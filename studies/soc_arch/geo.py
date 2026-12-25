"""Wires, area and heights of the chosen plan, with the formulas and measured constants of the network study (noc.py)."""
import math
M6, M7 = 11065, 10533                                                   # usable tracks per mm (measured, router report)
A_ROUTER = (4050.27 - 2238.74) / 128 / 5                                # um2 per wire and port (measured)
A_WORD = (821.99 - 383.07) / (4 * 128)                                  # um2 per bit and word of queue (measured)
DENS, RAM = .6, .043                                                    # density (assumed), um2 per bit of RAM (assumed)
HM, HS = 60, 60                                                         # header and handshake wires of a link of either plane
def router(w, ports=5, depth=10, oq=4):
    b = w + 60
    return (ports * b * A_ROUTER + (ports - 1) * b * (depth - 2) * A_WORD + ports * b * max(0, oq - 2) * A_WORD * (w >= 1024)) / DENS / 1e6
rm, rs = router(2048), router(576)
att = 1.2782 + .0509
scan = 128 * 180 / DENS / 1e6
nif = (2 * 2 * 64 * 64 * 16 * RAM + 25000 / DENS) / 1e6                  # result store and 25,000 um2 of logic (assumed)
tile = att + scan + nif + rm + rs
print(f"router 2048: {rm:.3f} mm2, 576: {rs:.3f}; tile {att:.3f} + scan {scan:.3f} + adapter {nif:.3f} + routers = {tile:.3f} mm2 = {tile ** .5:.3f} mm square")
T = 1.27
wm, ws = 2 * (2048 + 60), 2 * (576 + 60)
print(f"wires over a tile, each axis: {wm + ws}; M6 {(wm + ws) / (T * M6):.2f}, M7 {(wm + ws) / (T * M7):.2f}")
vec = 3 * .37 + 3 * .011185 / DENS * 1.0 + 3 * (1024 * 160 + 4096 * 128) * RAM / 1e6 + rm + rs + nif
print(f"vector tile: 3 clusters 1.11 + 3 norm blocks {3 * .011185 / DENS:.3f} + their RAM {3 * (1024 * 160 + 4096 * 128) * RAM / 1e6:.3f} + routers + adapter = {vec:.2f} mm2")
ring = 2 * (1792 + 40)
near = 8 * (2048 + 60)
top = 8 * ring / M6 / .8
bot = (near + 2 * 2 * (576 + 60)) / M6 / .8
print(f"channel above the array (8 ring links to the far stack at 80 %): {top:.2f} mm; below (8 links of the near stack, two of the second plane each way): {bot:.2f} mm")
h = 2 * (2.5 + top + 6 * T + bot) + T
print(f"height of the die needed: 2 x (2.5 + {top:.2f} + {6 * T:.2f} + {bot:.2f}) + {T} = {h:.2f} of 33 mm; array width {8 * T:.2f} mm")
above = 16 * ring + near + 2 * 2 * (576 + 60)
print(f"over the FP4 block: {above} wires = {above / M7:.2f} mm of M7: {above / M7 / 9.88:.2f} of 9.88 mm, {above / M7 / 11.88:.2f} of 11.88 mm")
n_att, n_vec, n_port = 96, 8, 32
edge = router(2048, 3) + router(576, 5)
r = (n_att + n_vec) * (rm + rs) + n_port * edge
print(f"routers per die: {r:.1f} mm2 ({(n_att + n_vec) * rm:.1f} memory plane, {(n_att + n_vec) * rs:.1f} second plane, {n_port * edge:.1f} at the HBM ports)")
six = 6 * (1.2782)
tot = dict(routers=r, tile_adapters=n_att * nif + n_vec * nif, general_attention=n_att * .0509, scan=n_att * scan, vector=n_vec * (vec - rm - rs - nif), port_buffers=32 * 128 * 8192 * RAM / 1e6, more_attention_tiles=six,
           activation_stores=2 * (75.5 - 37.7) * 1e6 * RAM / 1e6, control=3 * .093, control_clock=.3)
print({k: round(v, 2) for k, v in tot.items()}, "sum", round(sum(tot.values()), 1), "mm2 =", round(100 * sum(tot.values()) / 858, 1), "% of a die; without the 6 further tiles", round(sum(tot.values()) - six, 1))
# links: rate at the slow corner
print("ring link 1,792 bits:", 1792 / 8, "GB/s at 1 GHz,", round(1792 / 8 * .824, 1), "at 824 MHz; needed up 192 + 1.25 =", 193.3)
# ways on the die
for name, mm in (("ring link near", 8.3), ("far", 16.0)):
    print(name, mm, "mm:", math.ceil(mm / .9), "stages of 0.9 mm")
# drift between neighbours, hand rule of the network study: 10 % of the insertion delay that is not common, 767 ps per mm
for name, mm in (("neighbours in a column, trunk down the middle row", T), ("neighbours in a row at the end of the column", 0)):
    pass
print("trunk through row 8: insertion delay of the farthest tile", round((4 * T + 6 * T + bot) * .767, 2), "ns; two neighbours in a row share nothing after row 8:", round(2 * .1 * (6 * T + bot) * 767 + 2 * .1 * 725 / 1), "ps of 1,760")
