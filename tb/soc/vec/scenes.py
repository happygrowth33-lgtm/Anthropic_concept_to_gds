"""Scenes for the vector tile. Every function returns (Scene, options for the bench). Records that may run at the same time touch different places; the rest is chained through counters of the tile itself, as a table of a step does it."""
import numpy as np

import refvec as F

OWN, OUTSIDE, DONE = (1, 2, 3), 9, 61                                   # counters: one per lane (cluster), one that others add to, one at the controller


class Lanes:
    """Order between records. Every record adds to the counter of its lane at the tile itself. Records of one stage of a lane may overlap; those of the next stage wait for the sum of all earlier stages, so a sum names its records for certain."""

    def __init__(s, sc, starts=None):
        n = s.n = sc.z.clusters
        s.sc, s.sum, s.ends = sc, list(starts or [0] * n), [[v] for v in (starts or [0] * n)]
        s.hist = [[] for _ in range(n)]                                 # (stage, what a record touches)
        s.knows, s.pend = [[0] * n for _ in range(n)], [[0] * n for _ in range(n)]
        s.outside = 0
        for u, v in enumerate(s.sum):
            if v: sc.write(4 * OWN[u], v)

    stage = lambda s, u: len(s.ends[u])                                 # number of the open stage; ends[k] = sum when stages 1 .. k are done

    def close(s, u):
        if s.sum[u] == s.ends[u][-1]: return
        s.ends[u].append(s.sum[u])
        s.knows[u] = [max(a, b) for a, b in zip(s.knows[u], s.pend[u])]

    def place(s, u, touch, outside=0):
        """conditions of a record of lane u that touches (reads, writes); None if they would need three counters"""
        rd, wr = touch
        need = {}
        for v in range(s.n):
            for st, (a, b) in s.hist[v]:
                if st > need.get(v, 0) and (rd & b or wr & a or wr & b): need[v] = st
        if need.get(u) == s.stage(u): s.close(u)
        other = [(v, st) for v, st in need.items() if v != u and st > s.knows[u][v]]
        if len(other) > 1 or other and outside: return None
        f = dict(wait_cnt=OWN[u], wait_val=s.ends[u][-1] & 0xFFFF)
        if other:
            v, st = other[0]
            if st == s.stage(v): s.close(v)
            f.update(wait2_cnt=OWN[v], wait2_val=s.ends[v][st] & 0xFFFF)
            s.pend[u][v] = max(s.pend[u][v], st)
        elif outside:
            s.outside += outside
            f.update(wait2_cnt=OUTSIDE, wait2_val=s.outside & 0xFFFF)
        s.hist[u].append((s.stage(u), touch))
        if s.sc.r.random() < .5 and "wait2_cnt" in f:                   # the two conditions change places
            f = dict(wait_cnt=f["wait2_cnt"], wait_val=f["wait2_val"], wait2_cnt=f["wait_cnt"], wait2_val=f["wait_val"])
        return f

    def add(s, u, plain=False):
        """an ADD for the tile itself and random others"""
        z, r = s.sc.z, s.sc.r
        v = int(r.integers(1, 9))
        s.sum[u] += v
        xm, ym, far = 1 << z.x, 1 << z.y, 0
        if not plain and r.random() < .8:
            xm |= int(r.integers(0, 1 << 10)); ym |= int(r.integers(0, 1 << (4 if z.demo else 13)))
            if z.dies == 2: far = int(r.choice([0, 2]))
        return dict(add_cnt=OWN[u], add_val=v, add_xm=xm, add_ym=ym, add_far=far)

    def deliver(s, r):
        """the ADDs from outside, some time after the record that waits for them"""
        sc = s.sc
        have = sc.__dict__.setdefault("given", 0)
        if s.outside > have:
            if r.random() < .8: sc.sleep(0, int(r.integers(1, 400)))
            while s.outside > have:
                v = min(s.outside - have, int(r.integers(1, 256)))
                sc.send_add(OUTSIDE, v)
                have += v
            sc.given = have

    def finish(s, base, half=0):
        """when everything is done, every RAM goes to the memory; then the counters and the errors are read"""
        sc, z = s.sc, s.sc.z
        for u in range(s.n):
            s.close(u)
            sc.loose = True
            sc.record("vec_move", unit=u, dir=1, half=half, addr=4 * (base + u * 4096), words1=511, wait_cnt=OWN[u], wait_val=s.ends[u][-1] & 0xFFFF, add_cnt=DONE, add_val=1, add_xm=1 << z.ctl[0], add_ym=1 << z.ctl[1], refuse=False)
            sc.loose = False
        sc.wait_count(DONE, s.n)
        sc.quiet()
        for u in range(s.n): sc.read(4 * OWN[u], s.sum[u] & 0xFFFF, f"counter {OWN[u]}")
        sc.read(4 * OUTSIDE, s.outside & 0xFFFF, f"counter {OUTSIDE}")


def blocks(z, die, half, base, n): return {("m", die, half, b) for b in range(base >> 4, (base + n - 1 >> 4) + 1)}
def ram(u, at, n): return {("r", u, i) for i in range(at, at + n)}      # words of 256 bytes


def start(z, seed, starts=None):
    """a scene whose RAMs are filled with random bytes by one load of 512 words per cluster"""
    sc = F.Scene(z, seed)
    r = sc.r
    at = [int(r.integers(0, 1 << 25)) * 16 + int(r.integers(0, 16)) for _ in range(z.clusters)]
    for u, a in enumerate(at): sc.set(z.die, u % z.halves, 4 * a, r.integers(0, 256, F.RAM_N, np.uint8))
    sc.begin()
    q = Lanes(sc, starts)
    for u, a in enumerate(at):
        sc.record("vec_move", unit=u, half=u % z.halves, addr=4 * a, words1=511, **q.place(u, (blocks(z, z.die, u % z.halves, a, 512), ram(u, 0, 512))), **q.add(u), refuse=False)
    return sc, q


def moves(z, seed, n=128, big=.05, starts=None, dirs=(0, 1), wild=.2):
    """n random moves: directions, strides, sizes, conversions, dies; some read what an earlier one has stored"""
    sc, q = start(z, seed, starts)
    r = sc.r
    dump, dh = int(r.integers(0, 1 << 24)) * 16, int(r.integers(0, z.halves))
    taken = {("m", d, dh, b) for d in range(z.dies) for b in range(dump >> 4, (dump >> 4) + 256 * z.clusters)}
    areas, made = [], 0
    sizes = []
    while made < n:
        u, d = int(r.integers(0, z.clusters)), int(r.choice(dirs))
        half, where, conv = int(r.integers(0, z.halves)), 0, 0
        if d and z.dies == 2: where = int(r.integers(0, 3))
        if d >= 2:                                                      # activations: 72 bytes each; choices: 64 bytes each
            size = 72 if d == 2 else 64
            W, L = int(r.integers(1, 65 if d == 2 else 9)), int(r.integers(1, 5))
            line = -(-W * size // 64)
            rstep = line if r.random() < .5 else int(r.integers(0, line + 9))
            room = 2048 - (L - 1) * rstep - line
            at = room if r.random() < .1 else int(r.integers(0, room + 1))
            stride, addr = (int(r.integers(0, 300)), int(r.integers(0, (1 << 17) - 1200 - W))) if d == 2 else (int(r.integers(0, 9)) * 2, int(r.integers(0, 2)))
            words = {w for l in range(L) for w in ram(u, at + l * rstep >> 2, (at + l * rstep + line - 1 >> 2) - (at + l * rstep >> 2) + 1)}
            c = q.place(u, (words, set()), int(r.integers(1, 200)) if r.random() < wild else 0)
            if c is None: continue
            sc.record("vec_move", unit=u, dir=d, where=where, addr=addr, words1=W - 1, lines1=L - 1, stride=stride, ram=at, rstep=rstep, tag=made & 255, **c, **q.add(u), refuse=False)
            q.deliver(r); made += 1
            continue
        if d == 0 and r.random() < .25: conv = int(r.integers(1, 3))
        kind = r.random()
        if kind < big: W, L = int(r.integers(64, 257)), int(r.integers(1, 3))
        elif kind < .3: W, L = 1, int(r.integers(1, 97))
        else: W, L = int(r.integers(1, 17)), int(r.integers(1, 17))
        if conv: W = int(r.integers(1, 15 if conv == 1 else 16))
        wide = 2 * W if conv else W
        L = min(L, 512 // wide)
        rstep = wide if r.random() < .6 or L == 1 else int(r.integers(wide, 1 + (512 - wide) // (L - 1)))
        if d == 1 and r.random() < .1: rstep = int(r.integers(0, wide + 1))                                                # the same words to several places
        room = 512 - (L - 1) * rstep - wide
        at = room if r.random() < .1 else int(r.integers(0, room + 1))                                                    # one in ten ends with the last word of the RAM
        stride = int(r.choice([0, W, W, 16, 64, 16 * int(r.integers(1, 200)), int(r.integers(1, 1 << 10)), int(r.integers(1, 1 << 22))]))
        if d == 1: stride = max(stride, W)                              # two lines on one place: their order is not promised
        if conv: stride = 16 * int(r.integers(0, 100))
        base = int(r.integers(0, 1 << 29)) if r.random() < .75 or not areas else int(areas[int(r.integers(0, len(areas)))])
        if conv: base = base >> 4 << 4 | int(r.integers(2 if conv == 1 else 1, 17 - W))
        if base + stride * (L - 1) + W > 1 << 29: continue
        where_to = [f for f in (0, 1) if where in (f, 2)]
        mem = set().union(*(blocks(z, z.die ^ f, half, base + l * stride, W) for l in range(L) for f in where_to))
        words = set().union(*(ram(u, at + l * rstep, wide) for l in range(L)))
        if mem & taken: continue
        c = q.place(u, (words, mem) if d else (mem, words), int(r.integers(1, 200)) if r.random() < wild else 0)
        if c is None: continue
        sc.record("vec_move", gap=int(r.choice([0, 0, 3, 40, 200])), unit=u, dir=d, half=half, where=where, conv=conv, addr=4 * base, words1=W - 1, lines1=L - 1, stride=4 * stride, ram=4 * at, rstep=4 * rstep, tag=made & 255, **c, **q.add(u), refuse=False)
        sizes.append(W * L)
        if d and where != 1: areas.append(base)
        q.deliver(r); made += 1
    q.finish(dump, dh)
    return sc, {}
