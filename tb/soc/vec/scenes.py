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
def top(z): return 1 << (26 if z.demo else 29)                          # words of 256 bytes of a half that the 25 bits of a port reach: 2 or 16 ports of 8 GiB
def ram(u, at, n): return {("r", u, i) for i in range(at, at + n)}      # words of 256 bytes


def start(z, seed, starts=None):
    """a scene whose RAMs are filled with random bytes by one load of 512 words per cluster"""
    sc = F.Scene(z, seed)
    r = sc.r
    at = [int(r.integers(0, (top(z) >> 4) - 40)) * 16 + int(r.integers(0, 16)) for _ in range(z.clusters)]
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
    dump, dh = int(r.integers(0, (top(z) >> 4) - 800)) * 16, int(r.integers(0, z.halves))
    taken = {("m", d, dh, b) for d in range(z.dies) for b in range(dump >> 4, (dump >> 4) + 256 * z.clusters)}
    areas, made = [], 0
    sizes = []
    while made < n:
        u, d = int(r.integers(0, z.clusters)), int(r.choice(dirs))
        half, where, conv = int(r.integers(0, z.halves)), 0, 0
        if d and z.dies == 2: where = int(r.integers(0, 3))
        if d >= 2:                                                      # activations: 128 bytes each at even places; choices: 64 bytes each
            two = 2 if d == 2 else 1
            W, L = int(r.integers(1, 65 if d == 2 else 9)), int(r.integers(1, 5))
            line = two * W
            rstep = line if r.random() < .5 else two * int(r.integers(0, W + 9))
            room = 2048 - (L - 1) * rstep - line
            at = room if r.random() < .1 else two * int(r.integers(0, room // two + 1))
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
        base = int(r.integers(0, top(z))) if r.random() < .75 or not areas else int(areas[int(r.integers(0, len(areas)))])
        if conv: base = base >> 4 << 4 | int(r.integers(2 if conv == 1 else 1, 17 - W))
        if base + stride * (L - 1) + W > top(z): continue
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


# ------------------------------------------------------------------------------------------------ norm, rotation, rounding
def frequencies(r, theta=10000.0):
    """32 frequencies as fractions of a turn with 36 bits, the slow half slowed down further, as in tb/vec/test_norm.py"""
    w = theta ** (-np.arange(32) / 32) / (2 * np.pi)
    ramp = np.clip((np.arange(32) - 8) / 12, 0, 1)
    return [int(v) for v in np.rint(w * ((1 - ramp) + ramp / r.uniform(1, 60)) * 2.0**36).astype(np.int64)]


def command(beats, vecs, bf16=1, plain=0, rope=0, pos=0, e4m3=1, fp4=0, gain=0, same=0, deps=(0, 0), tag=0):
    return tag << 72 | beats - 1 << 62 | vecs - 1 << 54 | bf16 << 53 | plain << 52 | rope << 51 | pos << 31 | e4m3 << 30 | fp4 << 29 | gain << 17 | same << 16 | deps[0] << 8 | deps[1]


def norms(z, seed, n=30, token=True):
    """Commands of norm_rope_q8 in the order of tb/vec: first what a token needs in a layer, then random ones. Each: load the numbers, norm, store the result."""
    sc = F.Scene(z, seed)
    r, V = sc.r, F.VR
    gains = V.fp16_code((1 + r.normal(0, .2, 65536)) * np.sqrt(256.0)).astype("<u2")                                      # 128 KiB: gains everywhere, so that every address of a gain reads one
    at0 = [int(r.integers(0, 1 << 20)) * 16 + 7 for _ in range(z.clusters)]
    for a in at0: sc.set(z.die, 0, 4 * a, gains)
    jobs = []
    if token:
        jobs = [dict(vecs=24, d=256, rope=1, same=0, gain=0), dict(vecs=1, d=256, rope=1, gain=100, same=1), dict(vecs=16, d=128, rope=1, gain=200, same=0, e4m3=0, fp4=1), dict(vecs=1, d=128, rope=1, gain=300, same=0, e4m3=0, fp4=1),
                dict(vecs=1, d=7168, gain=1000, same=0, fp4=1), dict(vecs=1, d=8192, gain=1000, same=0, fp4=1)]
    for i in range(n):
        d = 16 * int(r.integers(1, 13)) if i % 5 else 8 * int(r.integers(8, 20))
        fmt = int(r.integers(1, 4)) if d % 16 == 0 else 1
        jobs.append(dict(vecs=int(r.integers(1, 9)), d=d, plain=int(r.random() < .2), rope=int(d >= 64 and r.random() < .6), e4m3=fmt & 1, fp4=fmt >> 1, gain=int(r.integers(0, 4096)), same=int(r.integers(0, 2)), wide=True))
    data = []
    for j in jobs:                                                      # the numbers of every command: normal ones, scales from 2^-30 to 2^30, zeros
        x = r.normal(0, 1, (j["vecs"], j["d"])) * 2.0 ** (r.uniform(-30, 30) if j.pop("wide", False) else r.uniform(-3, 6))
        if r.random() < .3: x[r.random(x.shape) < .3] = 0
        if r.random() < .1: x[0] = 0
        b = np.zeros(-(-2 * x.size // 256) * 256, np.uint8)
        b[:2 * x.size] = V.from_float(x).astype("<u2").view(np.uint8).ravel()
        a = int(r.integers(1 << 21, 1 << 22)) * 16 + int(r.integers(0, 16))
        sc.set(z.die, 0, 4 * a, b)
        data.append((a, len(b) // 256))
    sc.begin()
    for s in range(2): sc.frequencies(s, frequencies(r, 10000.0 if s == 0 else 5e6))
    q = Lanes(sc)
    for u, a in enumerate(at0): sc.record("vec_move", unit=u, addr=4 * a, words1=511, **q.place(u, (blocks(z, z.die, 0, a, 512), ram(u, 0, 512))), **q.add(u), refuse=False)
    for i, (j, (a, w)) in enumerate(zip(jobs, data)):
        u = i % z.clusters
        N, vecs = j["d"] * j["vecs"], j["vecs"]
        at = int(r.integers(0, 513 - w))                                # where the numbers lie in the RAM
        sc.record("vec_move", unit=u, addr=4 * a, words1=w - 1, ram=4 * at, **q.place(u, (blocks(z, z.die, 0, a, w), ram(u, at, w))), **q.add(u), refuse=False)
        off = int(r.integers(0, (512 * 256 - at * 256 - 2 * N) // 64 + 1)) % 4 if N * 2 % 256 else 0
        e8, f4 = j.get("e4m3", 1), j.get("fp4", 0)
        n8, n4 = -(-N // 64) if e8 else 0, -(-N // 128) * 2 if f4 else 0
        for _ in range(1000):                                           # results where neither numbers nor gains lie
            d8, d4 = int(r.integers(0, 2049 - n8)), int(r.integers(0, (2048 - n4) // 2 + 1)) * 2
            g, half = j["gain"], int(r.integers(0, 2))
            g0, g1 = (half * 65536 + 16 * g) // 64, (half * 65536 + 16 * g + 2 * (j["d"] if j["same"] else N) + 63) // 64
            inside = [(4 * at, 4 * at + -(-2 * N // 64))] + ([] if j.get("plain") else [(g0, min(g1, (half + 1) * 1024)), (half * 1024, half * 1024 + max(0, g1 - (half + 1) * 1024))])
            cross = lambda a, b: max(a[0], b[0]) < min(a[1], b[1])
            if not any(cross((d8, d8 + n8), k) or cross((d4, d4 + n4), k) for k in inside) and not (n8 and n4 and cross((d8, d8 + n8), (d4, d4 + n4))): break
        else: continue
        pos = int(r.integers(0, 1 << 20)) if j.get("rope") else int(r.integers(0, 1 << 20)) * int(r.random() < .5)
        exp = int(r.integers(-20, 21)) if r.random() < .3 else 0
        dep = V.deps_code(j["d"] * 10.0 ** r.uniform(-12, 0)) if r.random() < .5 else (0, 0)
        touch = (ram(u, 0, 512), ram(u, d8 // 4, (d8 + n8 + 3) // 4 - d8 // 4) | ram(u, d4 // 4, (d4 + n4 + 3) // 4 - d4 // 4))
        e = sc.record("vec_norm", unit=u, cmd=command(j["d"] // 8, vecs, plain=j.get("plain", 0), rope=j.get("rope", 0), pos=pos, e4m3=e8, fp4=f4, gain=g, same=j["same"], deps=dep, tag=i & 255), fset=int(r.integers(0, 2)), ghalf=half,
                      src=4 * at, dst8=d8, dst4=d4, exp=exp & 63, **q.place(u, touch), **q.add(u), refuse=False)
        for dst, k in ((d8, n8), (d4, n4)):                             # the words around the result
            if not k: continue
            f, l = dst // 4, (dst + k + 3) // 4
            to = int(r.integers(1 << 22, 1 << 23)) * 16
            sc.record("vec_move", unit=u, dir=1, addr=4 * to, words1=l - f - 1, ram=4 * f, **q.place(u, (ram(u, f, l - f), blocks(z, z.die, 0, to, l - f))), **q.add(u), refuse=False)
    q.finish(int(r.integers(1 << 23, 1 << 24)))
    return sc, {}
