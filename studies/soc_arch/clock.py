"""Phase drift between neighbours for three shapes of the clock trunk. Rule of the network study: every branch 10 % slower or faster after the
start (assumed), 767 ps per mm of trunk and 725 ps for the tree inside a tile (measured); allowed 1,760 ps with a crossing of 5 words."""
TW, TH, TOP, BOT, PORT = 1.40, 1.27, 3.35, 2.20, .31
PS, TREE, DRIFT, OK = 767, 725, .1, 1760
# y of the middle of a row, mm from the middle of row 8, upper half only (the lower half is the mirror image); row 7 port tile fills the channel, its router sits in the middle
y = {8: 0.0, 7: TH / 2 + BOT / 2}
for r in range(6, 0, -1):
    y[r] = TH / 2 + BOT + (6 - r + .5) * TH
y[0] = y[1] + TH / 2 + PORT / 2
x = lambda c: (c - .5) * TW                                             # mm from the west edge of the array
def path(shape, c, r):                                                  # list of (point) from the source to node (c, r): shared part = common prefix length
    if shape == "comb from the west":                                   # trunk along row 8 from the west, a vertical branch in every column
        return [("h8", x(c)), ("v%d" % c, y[r])]
    if shape == "comb from the middle":
        side = "e" if c > 4 else "w"
        return [("h8" + side, abs(x(c) - 4 * TW)), ("v%d" % c, y[r])]
    side = "e" if c > 4 else "w"                                        # spine in the middle, horizontal trunks in rows 8 and 7
    if r == 8:
        return [("h8" + side, abs(x(c) - 4 * TW))]
    return [("spine", y[7]), ("h7" + side, abs(x(c) - 4 * TW)), ("v%d" % c, abs(y[r] - y[7]))]
def own(a, b):                                                          # length of the two paths after their last common point
    la, lb = sum(d for _, d in a), sum(d for _, d in b)
    common = 0.0
    for (na, da), (nb, db) in zip(a, b):
        if na != nb:
            break
        common += min(da, db)
        if da != db:
            break
    return la - common, lb - common
for shape in ("comb from the west", "comb from the middle", "spine in the middle"):
    worst = {}
    for c in range(1, 9):
        for r in range(0, 9):
            for dc, dr, k in ((1, 0, "east-west"), (0, 1, "north-south")):
                if c + dc > 8 or r + dr > 8:
                    continue
                a, b = own(path(shape, c, r), path(shape, c + dc, r + dr))
                d = DRIFT * (2 * TREE + (a + b) * PS)
                if d > worst.get(k, (0,))[0]:
                    worst[k] = (d, (c, r), (c + dc, r + dr))
    print(f"{shape:22s}", {k: (round(v[0]), v[1], v[2]) for k, v in worst.items()}, "allowed", OK)
h = 2 * (2.5 + TOP + 6 * TH + BOT) + TH
M6, M7 = 11065, 10533
print(f"tile {TW} x {TH} = {TW * TH:.3f} mm2, parts 1.674 = {100 * 1.674 / TW / TH:.0f} %; height {h:.2f} of 33 mm; array {8 * TW:.2f} mm wide, x 13.7 to {13.7 + 8 * TW:.1f}; M7 {5500 / TW / M7:.2f}, M6 {5500 / TH / M6:.2f}; over the FP4 block {78720 / M7 / 11.68:.2f} of M7")
top2 = 8 * 2 * (1536 + 60) / M6 / .8
print(f"with ring links of 1,536 bits: channel {top2:.2f} mm, height {2 * (2.5 + top2 + 6 * TH + BOT) + TH:.2f}")
# the chosen shape: horizontal trunks in row 8 and along the array side of the channel, next to row 6
Y = TH / 2 + BOT
def chosen(c, r):
    side = "e" if c > 4 else "w"
    if r == 8:
        return [("h8" + side, abs(x(c) - 4 * TW))]
    return [("spine", Y), ("h7" + side, abs(x(c) - 4 * TW)), (("u%d" if r < 7 else "d%d") % c, abs(y[r] - Y))]
worst = {}
for c in range(1, 9):
    for r in range(0, 9):
        for dc, dr, k in ((1, 0, "east-west"), (0, 1, "north-south")):
            if c + dc <= 8 and r + dr <= 8:
                a, b = own(chosen(c, r), chosen(c + dc, r + dr))
                d = DRIFT * (2 * TREE + (a + b) * PS)
                if d > worst.get(k, (0,))[0]:
                    worst[k] = (d, (c, r), (c + dc, r + dr))
print("chosen: spine, trunks in row 8 and next to rows 6 and 10", {k: (round(v[0]), v[1], v[2]) for k, v in worst.items()}, f"= {100 * max(v[0] for v in worst.values()) / OK:.0f} % of {OK}; drift that would use all of it: {100 * DRIFT * OK / max(v[0] for v in worst.values()):.1f} %")
