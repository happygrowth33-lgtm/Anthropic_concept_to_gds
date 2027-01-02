"""Scenes with the programs of the vector tiles: single records of random shape (runs), every number chosen here and not taken from a model. What a program has to do comes from progs.py."""
import struct

import numpy as np

import build
import progs as G
import refvec as F
from scenes import DONE, OUTSIDE, OWN, Lanes, frequencies, ram, top

U, V = G.U, F.VR
ceil = G.ceil


def install(sc, d, table):
    """vec_run in the scene: progs.py works on the memory of the scene, its result becomes the packets that the tile has to send"""
    z = sc.z
    tile = G.Tile(d, z.die, z.x, lambda h, a, n: sc.get(z.die, h, a, n), table, sc.freq[0])
    fars = (0, 1) if z.dies == 2 else (0,)

    def run(sc, e, u, f):
        o = tile.run(f["prog"], f["args"])
        e.read, e.may = {(h, *z.at(w)) for h, w in o.read}, {(h, *z.at(w)) for h, w in o.may}
        for (h, w), part in sorted(G.words_of(o.write).items()):
            assert len(part) == 4, "a program writes whole words"
            b = b"".join(part[i] for i in range(4))
            p, wd = z.at(w)
            e.hwr.append((0, h, p, wd, b))
            sc.mem[F.key(z.die, h, p, wd)] = np.frombuffer(b, np.uint8)
        e.act += [(far, a, b) for a, b in o.act for far in fars]
        if U.PROG_AT[f["prog"]] == "choose":                            # whole tokens per packet: two with up to four choices, else one; the last choice of all has the mark; nothing to say: the mark alone, with a token of this tile
            k = len(o.cho[0]) if o.cho else 1
            x, n = [i for t in o.cho for i in t], k * (2 if k <= 4 else 1)
            mark = 1 << F.CHOF["last"][0]
            if x: x[-1] |= mark
            packs = [x[i:i + n] for i in range(0, len(x), n)] or [[mark | (z.die << d.vt | z.x - 1) << d.half + d.low << F.CHOF["token"][0]]]
            e.cho += [(far, 0, struct.pack("<8Q", *(q + [0] * 8)[:8])) for q in packs for far in fars]
        e.event += o.event
        sc.known[u][:] = False                                          # a program may leave anything in the RAM
    for at in U.PROG_AT: sc.programs[at] = run
    return tile


class Room:
    """places in the memory of the own die, given one after the other"""

    def __init__(s, sc):
        s.at = int(sc.r.integers(1, top(sc.z) >> 7)) * 64
        s.end = top(sc.z) * 4

    def take(s, units, align=4):
        a = -(-s.at // align) * align
        s.at = a + units
        assert s.at < s.end
        return a


def numbers(r, n, wild=False):
    """n BF16 numbers: normal ones with a common scale, a few zeros; wild: any exponent, both zeros, the largest number"""
    if wild:
        c = r.integers(0, 1 << 16, n)
        c = np.where(c & 0x7F80 == 0x7F80, c ^ 0x4000, c)
        return np.where(r.random(n) < .1, r.choice([0, 0x8000, 0x7F7F, 0xFF7F, 0x0080, 0x8080, 0x0001, 0x3F80], n), c)
    x = r.normal(0, 1, n) * 2.0 ** r.uniform(-6, 8)
    if r.random() < .3: x[r.random(n) < .2] = 0
    return V.from_float(x).astype(np.int64)


def near(r, x):
    """numbers that nearly cancel x, or lie up to 30 powers of two beside it"""
    k = r.random(len(x))
    y = np.where(k < .3, x ^ 0x8000, np.where(k < .5, (x ^ 0x8000) + r.integers(-3, 4, len(x)), (x + (r.integers(-30, 31, len(x)) << 7)) ^ (r.integers(0, 2, len(x)) << 15))) & 0xFFFF
    return np.where((y & 0x7F80) == 0x7F80, 0x3F81, y)


class Maker:
    """one random call of a program: parameters, data in the memory -> fields of the record"""

    def __init__(s, sc, d, room, small=True):
        s.sc, s.r, s.z, s.d, s.room, s.small = sc, sc.r, sc.z, d, room, small

    def pick(s, *a): return a[int(s.r.integers(0, len(a)))]

    def set(s, h, a, data):
        b = np.ascontiguousarray(data).view(np.uint8).ravel()
        s.sc.set(s.z.die, h, a, np.concatenate([b, np.zeros(-len(b) % 64, np.uint8)]))

    def tokens(s):
        d, r = s.d, s.r
        n = int(r.integers(1, 4)) if d.sets > 4 else int(r.integers(1, 3))
        first = int(r.integers(0, d.sets - n + 1))
        parts = int(r.integers(1, 4))
        s.tok = (first, n, int(r.integers(0, parts)), parts)
        s.lines = [(h, v + k) for h, v in U.groups_of(d, s.tok, s.z.die, s.z.x - 1) for k in range(4)]
        s.top_line = d.tokens >> d.half                                 # lines of a half

    def step(s, bytes_):
        """step of a line, in units"""
        u = ceil(bytes_, 64)
        return u if u in (1, 2) and s.r.random() < .8 else ceil(u, 4) * 4 + 4 * int(s.r.integers(0, 3))

    def region(s, step): return s.room.take(s.top_line * step + 4)

    def pieces(s, n, most=8, whole=False):
        """a line of n numbers from several tiles: pieces, outs, tstep, lstep and the place"""
        r = s.r
        c = [p for p in range(1, most + 1) if n % p == 0 and n // p % 32 == 0]
        p = int(r.choice(c)) if c else 1
        o = n // p
        size = ceil(2 * o, 64)
        if p == 1: t, l = s.step(2 * o), 0
        elif size >= 3 and r.random() < .5:                             # the pieces of a line one behind the other
            l = ceil(size, 4) * 4
            t = l * p + 4 * int(r.integers(0, 3))
        else:
            t = s.step(2 * o)
            l = s.top_line * t + 4 * int(r.integers(0, 5))
        return dict(p=p, o=o, t=t, l=l, at=s.room.take((s.top_line * t if p == 1 or l > t else t * s.top_line) + (l * p if l > t else 0) + 4))

    def fill(s, q, wild=.15):
        """numbers for the lines of the record"""
        for h, v in s.lines:
            for i in range(q["p"]): s.set(h, q["at"] + v * q["t"] + i * q["l"], numbers(s.r, q["o"], s.r.random() < wild).astype("<u2"))

    def gains(s, n):
        a = s.room.take(ceil(2 * n, 64) + 4)
        s.set(0, a, V.fp16_code((1 + s.r.normal(0, .2, n)) * np.sqrt(256.0)).astype("<u2"))
        return a

    def deps(s, n): return V.deps_code(n * 10.0 ** s.r.uniform(-12, 0)) if s.r.random() < .5 else (0, 0)
    def q(s): return s.pick(1, 2, 3, 4, 5, 8, 16)

    # -- one per program: (parameters, places, flags)
    def embed(s):
        D = 64 * s.pick(1, 2, 3, 4, 6, 8, 16)
        n = ceil(2 * D, 64)
        t = s.pick(n, n, n + 1, ceil(n, 4) * 4)
        words = int(s.pick(100, 5000, 1 << 17))
        if n % 4 == 0 and t % 4: t = ceil(t, 4) * 4
        num, tab = s.room.take(s.d.tokens // 16 + 4), s.room.take(words * t + 4)
        w = s.r.integers(0, words, s.d.tokens, np.uint32)
        s.set(0, num, w | (s.r.integers(0, 4096, s.d.tokens, np.uint32) << 20 if s.r.random() < .3 else 0))
        for h, v in s.lines: s.set(0, tab + int(w[int(s.d.token(h, v))]) * t, numbers(s.r, D).astype("<u2"))
        st = s.step(2 * D)
        return dict(D=D, tstep=t, rstep=st, q=s.q()), dict(numbers=num, table=tab, out=s.region(st))

    def forward(s):
        r, act = s.r, int(s.r.random() < .4)
        D = 128 * s.pick(1, 2, 2, 4, 6) if act else s.pick(64, 96, 128, 200, 256, 320, 512, 768) if s.small else s.pick(1024, 2048, 4096, 7168, 8192)
        rs, xs, nadd = s.step(2 * D), s.step(D), s.pick(0, 1, 1, 2, 2, 3, 6)
        R, X, O = s.region(rs), s.region(xs), s.region(rs)
        size = ceil(2 * D, 256) * 4
        if nadd > 1 and r.random() < .5: ast, ats = size, size * nadd
        else: ats = size; ast = s.top_line * ats if nadd > 1 else 0
        A = s.room.take(max(1, nadd) * max(ast, ats) + s.top_line * ats + 4)
        k, per, cs, C = 0, 0, 0, 0
        if nadd and r.random() < .5: k, per = int(r.integers(1, 9)), int(r.integers(1, 200)); cs = s.pick(1, 1, 2, 4); C = s.region(cs)
        for h, v in s.lines:
            x = numbers(r, D, r.random() < .2)
            s.set(h, R + v * rs, x.astype("<u2"))
            for i in range(nadd): s.set(h, A + v * ats + i * ast, (near(r, x) if r.random() < .5 else numbers(r, D, r.random() < .2)).astype("<u2"))
            if k:
                w = r.integers(0, 1 << 63, 8, np.uint64) & ~np.uint64(0x7FF << 16 | 1 << 45)
                w |= r.integers(0, nadd * per, 8).astype(np.uint64) << np.uint64(16) | (r.random(8) < s.pick(0, .5, 1, 1)).astype(np.uint64) << np.uint64(45)
                s.set(h, C + v * cs, w)
        de = s.deps(D)
        s.flags = int(r.random() < .6) | 2 * act
        room = (131072 if s.d.tokens > 100 else 2048) // s.d.tokens
        alen = int(r.integers(D // 128, room + 1)) if act else 0
        base = int(r.integers(0, room * s.d.tokens - alen * s.d.tokens + 1)) if act else 0
        return dict(D=D, rstep=rs, xstep=xs, nadd=nadd, atstep=ats if nadd else 0, astride=ast, deps_e=de[0], deps_m=de[1], abase=base, alen=alen, per_stack=per, cstep=cs, k=k), dict(r=R, r_out=O if s.flags & 1 else 0, add=A if nadd else 0, x=X, gain=s.gains(D), choices=C)

    def rope(s):
        H = s.pick(1, 2, 4, 8, 16) if s.small else s.pick(16, 24, 32)
        a, b = s.pieces(256 * H, 4), s.pieces(256, 4)
        s.fill(a); s.fill(b)
        qs = 4 * H + 4 * s.pick(0, 0, 1)
        de = s.deps(256)
        return dict(heads=H, q=s.q(), qpieces=a["p"], qouts=a["o"], qtstep=a["t"], qlstep=a["l"], kpieces=b["p"], kouts=b["o"], ktstep=b["t"], klstep=b["l"], qstep=qs, kesize=s.pick(4, 4, 8), deps_e=de[0], deps_m=de[1]), dict(yq=a["at"], yk=b["at"], q=s.region(qs), gain_q=s.gains(256), gain_k=s.gains(256), koff=s.koff)

    def relay(s):
        r = s.r
        n = s.pick(32, 64, 96, 128, 192, 256, 384, 512, 768, 1024) if s.small else s.pick(2048, 4096, 8192)
        a = s.pieces(n, 8)
        s.fill(a, 0)
        slot = ceil(a["o"], 64) + (s.pick(0, 1, 3) if r.random() < .3 else 0)
        xs = a["p"] * slot
        xs = xs if xs in (1, 2) else ceil(xs, 4) * 4 + 4 * s.pick(0, 0, 1)
        g, de = s.gains(n) if r.random() < .5 else 0, s.deps(n)
        return dict(q=s.q(), pieces=a["p"], outs=a["o"], tstep=a["t"], lstep=a["l"], xstep=xs, xlstep=slot, exp=int(r.integers(-32, 32)) if r.random() < .4 else 0, deps_e=de[0], deps_m=de[1]), dict(y=a["at"], x=s.region(xs), gain=g)

    def choose(s):
        r, most = s.r, 40 if s.z.demo else 384
        E = int(r.integers(8, most + 1))
        K = s.pick(4, 4, 4, 6, 6, 1, 2, 3, 5, 7, 8)
        a = s.pieces(ceil(E, 32) * 32, 6)
        s.fill(a, 0)
        bias = s.room.take(ceil(4 * E, 64) + 4)
        s.set(0, bias, (r.normal(0, s.pick(0, .01, .1), E) * 2**22).clip(-2**23 + 1, 2**23 - 1).astype("<i4"))
        cs = s.pick(1, 1, 2, 4)
        return dict(experts=E, k=K, pieces=a["p"], outs=a["o"], tstep=a["t"], lstep=a["l"], cstep=cs, q=s.q()), dict(logits=a["at"], bias=bias, choices=s.region(cs))

    def sample(s):
        r = s.r
        n = 32 * int(r.integers(1, 20)) if s.small else 8192
        a = s.pieces(n, 8)
        vocab = int(r.integers(max(1, n - 31), n + 1))
        num = s.room.take(s.d.tokens // 16 + 4)
        w = r.integers(0, vocab, s.d.tokens, np.uint32)
        for h, v in s.lines:
            x = numbers(r, n, r.random() < .3)
            if r.random() < .3: x[r.integers(0, n, 5)] = x[:vocab][np.argmax(np.where(x[:vocab] & 0x8000, -1, 1) * (x[:vocab] & 0x7FFF))]              # the largest one several times
            if r.random() < .1: x[:] = 0x8000
            for i in range(a["p"]): s.set(h, a["at"] + v * a["t"] + i * a["l"], x[i * a["o"]:(i + 1) * a["o"]].astype("<u2"))
            best = int(np.argmax(np.where(x[:vocab] & 0x7F80, np.where(x[:vocab] & 0x8000, -1, 1) * (x[:vocab] & 0x7FFF), 0)))
            w[int(r.integers(0, len(w)))] = best
            nxt = (v + 1) & (s.top_line - 1)
            if r.random() < .6: w[int(s.d.token(h, nxt))] = best        # often the draft behind it holds
        s.set(0, num, w | (r.integers(0, 4096, len(w), np.uint32) << 20 if r.random() < .3 else 0))
        return dict(vocab=vocab, q=s.q(), pieces=a["p"], outs=a["o"], tstep=a["t"], lstep=a["l"]), dict(logits=a["at"], numbers=num, step=int(r.integers(0, 1 << 16)))

    def make(s, name, koff):
        s.flags, s.koff = 0, koff
        s.tokens()
        par, at = getattr(s, name)()
        p = s.room.take(4)
        s.set(0, p, np.array([par[k] & 0xFFFFFFFF for k in U.PAR[name]] + list(s.r.integers(0, 1 << 32, 64 - len(par), np.uint32)), "<u4"))                    # what stands behind the parameters does not matter
        a = [s.tok[0] | s.tok[1] << 8 | s.tok[2] << 16 | s.tok[3] << 20 | s.flags << 24, p] + [at[k] for k in U.PROG[name]]
        return dict(prog=U.ENTRY_POINT[name], args=sum(int(v) << 32 * i for i, v in enumerate(a))), par, at


NAMES = ("embed", "forward", "rope", "relay", "choose", "sample")


def runs(z, seed, n=18, only=None, small=True, note=None):
    sc = F.Scene(z, seed)
    r = sc.r
    d = U.Die("demo" if z.demo else "chip")
    first, blob = build.programs()
    room = Room(sc)
    # requests: some live, some not; the lists of every request have a place of their own
    entry = {}
    for h in range(z.halves):
        for rho in range(d.requests):
            cap = int(r.integers(1, 5))
            pos = int(r.integers(0, cap * 1024 - 16))
            base = room.take(cap * 1024 * 8 + 64 * 64 * 5, 64)
            entry[h, rho] = (base // 64, pos, int(r.random() < .7), cap)
    koff = int(r.integers(0, 64))
    freq = frequencies(r, float(r.choice([1e4, 5e6])))
    sc.freq[0] = [int(v) for v in freq]
    table = lambda h, rho: entry[h, rho]
    m = Maker(sc, d, room, small)
    images = [room.take(2048, 64) for _ in range(z.clusters)]
    for a in images:
        b = r.integers(0, 256, F.RAM_N, np.uint8)                       # a program must not trust the content of the RAM
        b[first:first + len(blob)] = np.frombuffer(blob, np.uint8)
        sc.set(z.die, 0, a, b)
    calls = [(name, *m.make(name, koff)) for name in ([only] * n if only else [NAMES[i % len(NAMES)] for i in range(n)])]
    calls = [calls[i] for i in r.permutation(len(calls))]
    sc.begin()
    sc.frequencies(0, freq)
    for (h, rho), (base, len_, live, cap) in entry.items(): sc.request_table(h, rho, base, len_, live, int(r.integers(0, 1 << 25)), cap, int(r.integers(0, 32)))
    install(sc, d, table)
    q = Lanes(sc)
    for u, a in enumerate(images): sc.record("vec_move", unit=u, addr=a, words1=511, **q.place(u, (set(), ram(u, 0, 512))), **q.add(u), refuse=False)
    for i, (name, f, par, at) in enumerate(calls):
        u = i % z.clusters
        c = q.place(u, (ram(u, 0, 512), ram(u, 0, 512)), int(r.integers(1, 200)) if r.random() < .2 else 0)
        e = sc.record("vec_run", gap=int(r.choice([0, 0, 40])), unit=u, tag=i & 255, **f, **c, **q.add(u), refuse=False)
        e.name, e.par, e.at = name, par, at
        q.deliver(r)
    for u in range(z.clusters):                                         # the end: a load of one word per cluster behind everything
        q.close(u)
        sc.record("vec_move", unit=u, addr=images[0], wait_cnt=OWN[u], wait_val=q.ends[u][-1] & 0xFFFF, add_cnt=DONE, add_val=1, add_xm=1 << z.ctl[0], add_ym=1 << z.ctl[1], refuse=False)
    sc.wait_count(DONE, z.clusters)
    sc.quiet()
    for u in range(z.clusters): sc.read(4 * OWN[u], q.sum[u] & 0xFFFF, f"counter {OWN[u]}")
    sc.read(0x104, 0, "errors")
    for u in range(z.clusters): sc.read(0x124 + 4 * u, None, f"cycles {u}")
    return sc, dict(still=20000000)                                     # sums in software: a program may be silent for a long time
