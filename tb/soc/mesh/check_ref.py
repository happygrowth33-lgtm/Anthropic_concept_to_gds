#!/usr/bin/env python3
"""The reference of the router (ref_route.h, written from the text of soc.md 5.4) against the program of the plan (studies/soc_arch/route.py), before either is trusted.

  python tb/soc/mesh/check_ref.py            exit code 1 if they differ or if a rule of the network is broken

1. step by step: every router of the die, every port, every kind of packet that can arrive there; both have to give the same copies with the same masks;
2. way by way: the copies of ref_route.h are followed by this program, on one die whose bridge leads back into itself: every target once, nobody else;
3. circles: which queue waits for which other one, over all words with one target from every node to every other one, and that is complete: words with more targets wait for
   nothing else (checked with the ways of 2.). Without a circle nothing can stand still for ever, as long as the units and the bridge take what arrives.
"""
import ctypes
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "studies/soc_arch"))
import route as plan                                                    # noqa: E402

C = """
#include "ref_route.h"
extern "C" int step(const int *g, int plane, int X, int Y, int from, unsigned xm, unsigned ym, int kind, int far, unsigned *out) {
    Geo geo; geo.xl = g[0]; geo.yl = g[1]; geo.mid = g[2]; geo.tn = g[3]; geo.ts = g[4]; geo.edge = g[5];
    auto r = route(geo, plane, X, Y, from, xm, ym, kind, far);
    int n = 0;
    for (auto &c : r) { out[3*n] = c.port; out[3*n+1] = c.xm; out[3*n+2] = c.ym; n++; }
    return n;
}
"""


def library():
    d = Path(tempfile.mkdtemp(dir=os.environ.get("WORK_DIR", None)))
    (d / "ref.cpp").write_text(C)
    subprocess.run(["g++", "-O2", "-shared", "-fPIC", f"-I{HERE}", str(d / "ref.cpp"), "-o", str(d / "ref.so")], check=True)
    lib = ctypes.CDLL(str(d / "ref.so"))
    shutil.rmtree(d)                                                    # it stays loaded
    buf = (ctypes.c_uint * 64)()

    def step(geo, plane, x, y, src, xm, ym, kind, far):
        n = lib.step((ctypes.c_int * 6)(*geo), plane, x, y, src, xm, ym, kind, far, buf)
        return [(buf[3 * i], buf[3 * i + 1], buf[3 * i + 2]) for i in range(n)]
    return step


OWN, N, S, W, E = range(5)
NAME = "ONSWE"
MOVE = {N: (0, -1), S: (0, 1), W: (-1, 0), E: (1, 0)}
BACK = {N: S, S: N, W: E, E: W}
FULL = (8, 12, 6, 5, 7, 1 << 4 | 1 << 6 | 1 << 8)
bits = lambda m: [i for i in range(32) if m >> i & 1]
bare = lambda geo: {0, geo[1]} - set(geo[2:5])                          # rows of far ports: the memory plane has no wires along them


def can_arrive(geo, plane, x, y, src, xm, ym, hwr, far):
    """may a word with these masks stand at this port? Only what an earlier router can have sent; the ports without a wire are left out"""
    xl, yl, mid, tn, ts, edge = geo
    turn = tn if y < mid else ts
    if src == N and y == 0 or src == S and y == yl: return False
    if plane == 0 and src in (W, E) and y in (0, yl): return False
    if src == W and x == 1 and not (plane == 1 and edge >> y & 1): return False
    own = src in (OWN, N, S) or (src == W and x == 1)
    if far:                                                             # on its way to the bridge: down to the row, then east
        row = mid if plane or y == mid else turn
        if src == E or (src == W and x > 1 and y != row): return False
        return not (src == N and y > row or src == S and y < row)
    if hwr:
        if len(bits(xm)) != 1 or len(bits(ym)) != 1: return False
        tx, ty = bits(xm)[0], bits(ym)[0]
        if tx == 0 or tx > xl or ty > yl: return False
        t = tn if ty < mid else ts
        if src == N: return (ty if x == tx else t) >= y                 # came from above, will not go back
        if src == S: return (ty if x == tx else t) <= y
        if src == W: return x > 1 and y == t and tx >= x
        if src == E: return y == t and tx <= x
        return True
    if src == N: return ym & ((1 << y) - 1) == 0
    if src == S: return ym >> (y + 1) == 0
    if own: return True
    if y != mid and ym != 1 << y: return False                          # along a row only for this row, but for words of the bridge
    return (xm >> (x + 1) == 0) if src == E else (xm & ((1 << x) - 1) == 0 and (ym == 1 << y))


def steps(step, rnd, count):
    xl, yl, mid, tn, ts, edge = FULL
    n = 0
    for _ in range(count):
        plane, x, y, src = rnd.randrange(2), rnd.randrange(1, xl + 1), rnd.randrange(yl + 1), rnd.randrange(5)
        far = rnd.random() < .2
        hwr = plane == 0 and rnd.random() < .5
        if hwr: xm, ym = 1 << rnd.randrange(1, xl + 1), 1 << rnd.choice((0, tn, ts, yl))
        else:
            xm = rnd.choice((1 << rnd.randrange(0 if plane else 1, xl + 1), rnd.getrandbits(xl + 1) & (~0 if plane else ~1)))
            ym = rnd.choice((1 << rnd.randrange(yl + 1), 1 << y, rnd.getrandbits(yl + 1), rnd.getrandbits(yl + 1) & rnd.getrandbits(yl + 1)))
            if xm & 1 and xm != 1: ym &= edge                           # x = 0 only where a node is, alone or with the others of these rows
            if xm == 1: ym &= edge
        if not xm or not ym or not can_arrive(FULL, plane, x, y, src, xm, ym, hwr, far): continue
        kind = 2 if hwr else (0 if plane == 0 else rnd.randrange(9))
        mine = step(FULL, plane, x, y, src, xm, ym, kind, far)
        came = "O" if src == W and x == 1 else NAME[src]                # the plan calls the port of an edge node an own port
        theirs = [(NAME.index(o), a, b) for o, a, b in plan.route(plane, x, y, came, xm, ym, hwr, far)]
        assert sorted(mine) == sorted(theirs), (plane, x, y, NAME[src], bin(xm), bin(ym), hwr, far, mine, theirs)
        assert all(o != src or came == "O" for o, _, _ in mine), ("back", plane, x, y, NAME[src], bin(xm), bin(ym), mine)     # only a node that names itself gets its word back
        n += 1
    return n


def follow(step, geo, plane, x, y, xm, ym, kind, far, dep):
    """the nodes that get a copy. The bridge leads back into the same die (both dies are equal, so a circle over two dies is a circle here too)"""
    xl, yl, mid, tn, ts, edge = geo
    got, src = [], OWN
    if x == 0: x, src = 1, W
    if x == xl + 1: x, src = xl, E                                      # a node behind the bridge
    todo = [(x, y, src, xm, ym, far, ("in", x, y, src))]
    while todo:
        x, y, src, a, b, f, link = todo.pop()
        for port, xa, yb in step(geo, plane, x, y, src, a, b, kind, f):
            if port == OWN: got.append((x, y)); continue
            nx, ny = x + MOVE[port][0], y + MOVE[port][1]
            wire = (plane, x, y, port)
            if dep is not None: dep[link].add(wire)
            if port in (W, E) and plane == 0: assert y not in bare(geo), "no such wire"
            if 1 <= nx <= xl and 0 <= ny <= yl: todo.append((nx, ny, BACK[port], xa, yb, f, wire))
            elif nx == 0: assert plane == 1 and edge >> ny & 1, ("nobody there", x, y); got.append((0, ny))
            elif nx == xl + 1 and f and (ny == mid or plane == 0 and ny in (tn, ts)):
                t = bits(yb)[0]
                row = mid if plane else (tn if t < mid else ts)
                into = ("bridge", plane, row)
                if dep is not None: dep[wire].add(into)
                todo.append((xl, row, E, xa, yb, False, into))
            else: raise AssertionError(("leaves the die", x, y, NAME[port]))
    return got


def ways(step, geo, rnd, count, dep, loose=False):
    xl, yl, mid, tn, ts, edge = geo
    cols, rows = list(range(1, xl + 1)), list(range(yl + 1))
    left = [y for y in rows if edge >> y & 1]
    for _ in range(count):
        plane, far = rnd.randrange(2), rnd.random() < .3
        x, y = rnd.choice(cols), rnd.choice(rows)
        if plane and left and rnd.random() < .2: x, y = 0, rnd.choice(left)
        if plane == 0 and rnd.random() < .5:
            to = [r for r in rows if r != mid or mid in (tn, ts)] if loose else sorted({0, tn, ts, yl})  # writes go to ports, and ports stand in these rows only
            xm, ym, kind = 1 << rnd.choice(cols), 1 << rnd.choice(to), 2
        else:
            if plane == 0: far = False                                  # only writes cross on the memory plane
            kind = rnd.choice((0, 1, 3)) if plane == 0 else rnd.randrange(9)
            xs = rnd.sample(cols, rnd.choice((1, 1, 2, xl, rnd.randrange(1, xl + 1))))
            ys = rnd.sample(rows, rnd.choice((1, 1, 2, rnd.randrange(1, len(rows) + 1))))
            if plane == 0: ys = [r for r in ys if r not in bare(geo)] or [mid]    # blocks go to tiles and vector tiles
            if plane == 1 and left and rnd.random() < .3: xs, ys = [0] + (xs if rnd.random() < .5 else []), rnd.sample(left, rnd.randrange(1, len(left) + 1))
            xm, ym = sum(1 << i for i in xs), sum(1 << i for i in ys)
        got = follow(step, geo, plane, x, y, xm, ym, kind, far, dep)
        want = [(i, j) for i in bits(xm) for j in bits(ym)]
        assert sorted(got) == sorted(want), (geo, plane, (x, y), bin(xm), bin(ym), kind, far, sorted(got))
    return count


def every(step, geo):
    """which wire waits for which other one, over every word with one target that is allowed: every node to every other one, all classes of words"""
    xl, yl, mid, tn, ts, edge = geo
    left = [(0, y) for y in range(yl + 1) if edge >> y & 1]
    tiles = [(x, y) for y in range(yl + 1) for x in range(1, xl + 1)]
    ports = sorted({0, tn, ts, yl})
    dep, n = defaultdict(set), 0
    for a in tiles + left:
        for b in tiles + left:
            for plane, kind, far in ((0, 0, False), (0, 2, False), (0, 2, True), (1, 0, False), (1, 0, True)):
                if plane == 0 and (not a[0] or not b[0] or (b[1] not in ports if kind == 2 else b[1] in bare(geo))): continue
                got = follow(step, geo, plane, *a, 1 << b[0], 1 << b[1], kind, far, dep)
                assert got == [b], (geo, plane, a, b, kind, far, got)
                n += 1
    return n, dep


def circle(dep):
    into = defaultdict(int)
    for a in dep:
        for b in dep[a]: into[b] += 1
    names = set(dep) | set(into)
    free = [a for a in names if not into[a]]
    seen = 0
    while free:
        a = free.pop(); seen += 1
        for b in dep.get(a, ()):
            into[b] -= 1
            if not into[b]: free.append(b)
    return len(names) - seen, len(names)


if __name__ == "__main__":
    step, rnd, out = library(), random.Random(5), {}
    out["steps equal to the plan"] = steps(step, rnd, 400_000)
    for name, geo, count in (("8 x 13", FULL, 200_000), ("3 x 3", (3, 2, 1, 1, 1, 1 << 1), 30_000), ("3 x 4, writes turn in the last row", (3, 3, 3, 3, 3, 1 << 1 | 1 << 3), 30_000)):
        n1, dep = every(step, geo)
        some = defaultdict(set)
        n = ways(step, geo, rnd, count, some)
        more = sum(len(v - dep.get(k, set())) for k, v in some.items() if k[0] != "in")
        assert not more, (name, "words with several targets wait for something else", more)
        bad, all_ = circle(dep)
        out[name] = {"words with one target, all": n1, "ways with any targets": n, "wires in a circle": bad, "wires": all_}
    print(json.dumps(out, indent=1))
    sys.exit(any(isinstance(v, dict) and v["wires in a circle"] for v in out.values()))
