"""Phase drift between neighbours with 64 tiles per die. Every branch gets 10 % slower or faster after the start (assumed); 767 ps per mm of trunk, 725 ps for the tree inside a tile (measured, network study); a station in every tile that chooses
where its clock comes from and drives the next one: 70 ps (assumed). Coordinates: column c 1..8 pitch 1.27 mm, rows 0..12."""
PS, TREE, ST, DRIFT, OK = 767, 725, 70, .1, 1760
TX, TY, NEAR, VEC = 1.27, 2.15, 1.5, 2.2
y = {6: 0.0, 5: -(VEC + NEAR) / 2}
for k in range(4): y[4 - k] = -(VEC / 2 + NEAR + (k + .5) * TY)
y[0] = y[1] - TY / 2 - .7
for r in range(7, 13): y[r] = -y[12 - r]
def fish(c, r):                                                         # spine through the tiles of column 4 from row 6 outwards, a branch in every row
    p = [("s", 6, k, abs(y[k + (1 if r > 6 else -1)] - y[k]) * PS + ST) for k in (range(6, r) if r > 6 else range(6, r, -1))]
    return p + [("b", r, k, TX * PS + ST) for k in (range(4, c) if c > 4 else range(4, c, -1))]
def comb(c, r):                                                         # the shape of the first issue: trunk in row 6 and beside the near ports, a branch in every column
    side = 1 if c > 4 else 0
    p = [("m", 0, k, TX * PS) for k in range(4, c)] if c > 4 else [("m", 1, k, TX * PS) for k in range(4, c, -1)]
    return p + [("c", c, k, abs(y[k + (1 if r > 6 else -1)] - y[k]) * PS) for k in (range(6, r) if r > 6 else range(6, r, -1))]
for name, path in (("branch in every column", comb), ("branch in every row, forwarded from tile to tile", fish)):
    worst = {}
    for c in range(1, 9):
        for r in range(13):
            for dc, dr, k in ((1, 0, "in x"), (0, 1, "in y")):
                if c + dc > 8 or r + dr > 12: continue
                a, b = set(path(c, r)), set(path(c + dc, r + dr))
                d = DRIFT * (2 * TREE + sum(p[3] for p in a ^ b))
                if d > worst.get(k, (0,))[0]: worst[k] = d, (c, r)
    w = max(v[0] for v in worst.values())
    print(f"{name}: worst neighbours", {k: (round(v[0]), v[1]) for k, v in worst.items()}, f"ps of {OK} allowed; all used at {100 * DRIFT * OK / w:.1f} % drift")
need = 1150
for start, ring in ((2, 5), (3, 6)):
    e = (start - 2) * 1000 + 1762 + 258
    print(f"reading starts {start} registers after the first write, ring of {ring}: from the write of a word to the edge that reads it {e} ps less the drift: {e - need} at {need}, {e - 1445} at 1,445, {e - OK} at {OK}")
