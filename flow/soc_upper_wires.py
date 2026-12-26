"""Draws the wires of a link on the two upper layers with their via stacks, for the rule check: 32 straight wires of 12 um on M8 (east-west) and 32 on M9 (north-south), each with one stack
down to M7 at both ends, where the repeaters are. Run it with a Python that has klayout.db (the flow's container has one):
   python soc_upper_wires.py <gds> <width nm> <pitch on M8 nm> <pitch on M9 nm> [router]
"router" takes the default vias of the kit's LEF (VIA78, VIA89) instead of ours. Ours: V7 as high as the wire or the pad on M8 is wide (V7.M8.AUX.2), stacks in steps so that vias
keep 45 nm (V7) and 57 nm (V8), pads on M8 of 96 x 80 nm (0.0077 um2, M8.A.1), all M7 on its grid of 32 nm."""
import sys
import klayout.db as db
gds, w, p8, p9, kit = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), "router" in sys.argv[5:]
N, L = 32, 12000
ly = db.Layout(); ly.dbu = 0.00025; top = ly.create_cell("soc_upper")
lay = dict(M7=(70, 0), V7=(75, 0), M8=(80, 0), V8=(85, 0), M9=(90, 0)); lay = {k: ly.layer(*v) for k, v in lay.items()}
def box(l, x0, y0, x1, y1): top.shapes(lay[l]).insert(db.Box(*[round(v * 4) for v in (x0, y0, x1, y1)]))
def mid(l, x, y, dx, dy): box(l, x - dx / 2, y - dy / 2, x + dx / 2, y + dy / 2)
track = lambda x: round((x - 16) / 64) * 64 + 16                          # centre of the nearest wire on M7
def down(x, y, high, y_end):                                              # V7 and the wire on M7 to y_end
    if kit: mid("M8", x, y, 54, 40); high = 32
    mid("V7", x, y, 32, high); ya, yb = sorted((y - (high / 2 + 11) * (1 if y_end > y else -1), y_end)); box("M7", x - 16, ya, x + 16, yb)
step = 1 if p8 < 160 else 2                                               # M7 goes south from the west end and from the east end, one track further for every wire
for k in range(N):                                                        # M8, east-west
    y, xa, xb = k * p8, track(0) + 64 * step * k, track(L) + 64 * step * k
    mid("M8", (xa + xb) / 2, y, xb - xa + 2 * (16 + 11), w)
    for x in (xa, xb): down(x, y, w, -1000)
x0, y0 = 20000, 0
for k in range(N):                                                        # M9, north-south
    x = x0 + k * p9; row = (k % 3) * 160 if p9 < 240 else 0; ya, yb = y0 + row, y0 + L + row
    mid("M9", x, (ya + yb) / 2, w, yb - ya + 2 * 40)
    for y, end in ((ya, y0 - 1000), (yb, y0 + L + 1400)):
        mid("V8", x, y, 40, 40)
        if kit: mid("M8", x, y, 40, 40)
        else: mid("M8", x, y, 96, 80)
        down(track(x), y, 80, end)
ly.write(gds); b = top.dbbox(); print(f"{gds}: {N} wires on M8, {N} on M9, width {w} nm, pitch {p8} and {p9} nm, {'vias of the LEF' if kit else 'our vias'}, {b.width():.2f} x {b.height():.2f} um")
