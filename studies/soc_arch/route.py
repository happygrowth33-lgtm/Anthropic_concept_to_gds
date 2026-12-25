"""The routing rule of the brief, both planes, both dies: every target gets exactly one copy, nobody else gets one, and the links wait for each other without a circle.
A packet is one word. route(plane, x, y, came from, xm, ym, hwr, far) gives the copies: (direction, xm, ym). Directions: N (y - 1), S, W (x - 1), E, O (own node)."""
import random
from collections import defaultdict
RH = 4                                                                  # rows of attention tiles in a half
MID, LAST = RH + 2, 2 * RH + 4                                          # row of the vector tiles; last row
PORT_ROWS = (0, MID - 1, MID + 1, LAST)
WEST = {(0, 4), (0, MID), (0, LAST - 4)}                                # engine adapter, controller, engine adapter: second plane; (9, MID) is the bridge
def bits(m): return [i for i in range(17) if m >> i & 1]
def half_row(y): return MID - 1 if y < MID else MID + 1                 # the row in which writes change the column
def route(plane, x, y, src, xm, ym, hwr, far):
    out = []
    if far:                                                             # to the bridge: the three middle rows of the memory plane, the middle row of the second plane
        r = MID if plane or y == MID else half_row(y)
        return [("N" if r < y else "S", xm, ym)] if y != r else [("E", xm, ym)]
    if hwr:                                                             # memory plane, one target: column to the row of the near ports, along it, then to the port
        tx, ty = bits(xm)[0], bits(ym)[0]
        if x != tx:
            r = half_row(ty)
            return [("N" if r < y else "S", xm, ym)] if y != r else [("E" if tx > x else "W", xm, ym)]
        return [("O", xm, ym)] if y == ty else [("N" if ty < y else "S", xm, ym)]
    near = 1 << x | (x == 1)                                            # this column; the nodes at x = 0 belong to column 1
    up, down, here = ym & (1 << y) - 1, ym >> y + 1 << y + 1, ym >> y & 1
    left, right = xm & (1 << x) - 1, xm >> x + 1 << x + 1
    if src in "NSO":
        if up and src != "N": out.append(("N", xm, up))
        if down and src != "S": out.append(("S", xm, down))
        if here:
            if xm >> x & 1: out.append(("O", xm, ym))
            if left: out.append(("W", left, 1 << y))
            if right: out.append(("E", right, 1 << y))
    else:                                                               # in a row: came from the east side = goes west
        on = left if src == "E" else right
        mine = xm & near if y == MID and ym != 1 << MID else 0          # from the bridge: columns are served from the middle row
        rest = on & ~mine
        if rest: out.append(("W" if src == "E" else "E", rest, ym))
        if mine:
            if up: out.append(("N", mine, up))
            if down: out.append(("S", mine, down))
            if here and mine >> x & 1: out.append(("O", mine, 1 << y))
            if here and mine & 1: out.append(("W", 1, 1 << y))
        elif xm >> x & 1 and here:
            out.append(("O", xm, ym))
    return out
STEP = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}
BACK = {"N": "S", "S": "N", "W": "E", "E": "W"}
def is_router(x, y): return 1 <= x <= 8 and 0 <= y <= LAST
def send(plane, die, x, y, xm, ym, hwr=False, far=False, dep=None, first=None):
    """follows all copies; returns the list of (die, x, y) that got one"""
    got, work = [], []
    if (x, y) in WEST: work.append((die, 1, y, "O", xm, ym, far, ("in", die, x, y)))   # the port of an edge node counts as an own port
    else: work.append((die, x, y, "O", xm, ym, far, ("in", die, x, y)))
    n = 0
    while work:
        n += 1
        assert n < 2000, "runs in a circle"
        d, x, y, src, xm, ym, f, link = work.pop()
        for o, a, b in route(plane, x, y, src, xm, ym, hwr, f):
            if o == "O":
                got.append((d, x, y)); continue
            nx, ny = x + STEP[o][0], y + STEP[o][1]
            new = (plane, d, x, y, o)
            if dep is not None: dep[link].add(new)
            if is_router(nx, ny):
                assert not (plane == 0 and y in (0, LAST) and o in "EW"), "no such link"
                work.append((d, nx, ny, BACK[o], a, b, f, new))
            elif nx == 9 and f and (ny == MID or plane == 0 and abs(ny - MID) == 1):  # bridge: other die, turned by half a turn, own coordinates
                e = 1 - d
                if plane == 0:
                    r = half_row(bits(b)[0])
                    work.append((e, 8, r, "E", a, b, 0, ("bridge", plane, d, r)))
                    if dep is not None: dep[new].add(("bridge", plane, d, r))
                else:
                    work.append((e, 8, MID, "E", a, b, 0, ("bridge", plane, d, MID)))
                    if dep is not None: dep[new].add(("bridge", plane, d, MID))
            else:
                got.append((d, nx, ny))
    return got
def circle(dep):
    deg, nodes = defaultdict(int), set(dep)
    for a in list(dep):
        for b in dep[a]: deg[b] += 1; nodes.add(b)
    q = [a for a in nodes if not deg[a]]; seen = 0
    while q:
        a = q.pop(); seen += 1
        for b in dep.get(a, ()):
            deg[b] -= 1
            if not deg[b]: q.append(b)
    return len(nodes) - seen
if __name__ == "__main__":
    rnd = random.Random(1)
    TILES = [(x, y) for x in range(1, 9) for y in list(range(1, RH + 1)) + list(range(MID + 2, LAST))]
    VEC = [(x, MID) for x in range(1, 9)]
    PORTS = [(x, y) for x in range(1, 9) for y in PORT_ROWS]
    ALL2 = TILES + VEC + PORTS + sorted(WEST) + [(9, MID)]
    mem, sec, cases = defaultdict(set), defaultdict(set), 0
    def one(plane, d, s, xs, ys, **k):
        global cases
        cases += 1
        xm, ym = sum(1 << x for x in xs), sum(1 << y for y in ys)
        got = send(plane, d, *s, xm, ym, dep=mem if plane == 0 else sec, **k)
        e = 1 - d if k.get("far") else d
        want = sorted((e, x, y) for x in xs for y in ys)
        assert sorted(got) == want, (plane, d, s, xs, ys, k, len(got), len(want))
    # memory plane: reads from every port to rectangles of tiles in one or both halves, and to vector tiles
    for d in (0, 1):
        for p in PORTS:
            for _ in range(150):
                w, h = rnd.choice((1, 2, 4, 8)), rnd.choice((1, 2, 4))
                x0, y0 = 1 + w * rnd.randrange(8 // w), h * rnd.randrange(RH // h)
                rows = [1 + y0 + i for i in range(h)]
                rows = rnd.choice((rows, [r + RH + 3 for r in rows], rows + [r + RH + 3 for r in rows]))
                cols = sorted(rnd.sample(range(1, 9), rnd.randrange(1, 9))) if rnd.random() < .3 else list(range(x0, x0 + w))
                one(0, d, p, cols, rows)
            for x in range(1, 9): one(0, d, p, [x], [MID])
        for s in TILES + VEC:                                           # writes to every port of both dies
            for p in PORTS:
                one(0, d, s, [p[0]], [p[1]], hwr=True)
                one(0, d, s, [p[0]], [p[1]], hwr=True, far=True)
    # second plane: every pair, many groups; to the other die with groups too
    for d in (0, 1):
        for s in ALL2[:-1]:
            for t in ALL2[:-1]:
                if s != t:
                    one(1, d, s, [t[0]], [t[1]])
                one(1, d, s, [t[0]], [t[1]], far=True)
            for _ in range(40):
                xs = sorted(rnd.sample(range(1, 9), rnd.randrange(1, 9)))
                ys = rnd.choice(([0], [MID - 1], [MID + 1], [LAST], [MID], list(range(1, RH + 1)), list(range(1, RH + 1)) + list(range(MID + 2, LAST)), sorted(rnd.sample(range(LAST + 1), rnd.randrange(1, 6)))))
                one(1, d, s, xs, ys)
                one(1, d, s, xs, ys, far=True)
            one(1, d, s, [0], [4, LAST - 4]); one(1, d, s, [0], [4, LAST - 4], far=True)
            one(1, d, s, [0], [4, MID, LAST - 4], far=True); one(1, d, s, list(range(0, 9)), [4, MID, LAST - 4], far=True); one(1, d, s, [1, 2, 3], [MID, MID + 2], far=True)
    print(cases, "packets, every target exactly once")
    print("links that wait in a circle: memory plane", circle(mem), "of", len(mem), "; second plane", circle(sec), "of", len(sec))
    both = {**mem, **sec}
    ew = {(l[2], l[3], l[4]) for l in mem if l[0] == 0 and l[4] in "EW"}
    print("rows of the memory plane with links east-west:", sorted({y for _, y, _ in ew}))
