"""Scenes with the list program of the bench (tests.S): all units of a cluster driven directly from a program, in any order and overlapping (units), and everything that goes wrong (wrong, killed). The program carries out a list of
{what, address, value}; the interpreter below does the same on the RAM of the reference, with the units of refvec.py. So it is tested what the hardware does with a command, not whether a program of sw/vec needs it."""
import subprocess

import numpy as np

import build
import refvec as F
import runs
from scenes import DONE, OWN, Lanes, command, frequencies, ram, start, top

V = F.VR
MAP = 0x100000
MOVE, NORM, EVENT, MOVES, NORMS, EVENTS, END, SHAPE, FAIL, RECORD, ROUTE, ROUTES, SUM, SUMS, TABLE = (MAP + a for a in (0, 0x40, 0x80, 0xC0, 0xC4, 0xC8, 0xCC, 0xD0, 0xD8, 0x100, 0x140, 0x148, 0x150, 0x15C, 0x400))
W, WAIT, COPY, SPIN, HALF, BAD, UNTIL = 1, 2, 3, 4, 5, 6, 7


def code():
    o = build.WORK / "tests"
    src = build.HERE / "tests.S"
    if not o.with_suffix(".bin").exists() or o.with_suffix(".bin").stat().st_mtime < src.stat().st_mtime:
        build.sh("clang", "--target=riscv32-unknown-elf", "-march=rv32i", "-mabi=ilp32", "-mno-relax", "-c", src, "-o", o.with_suffix(".o"))
        build.sh("llvm-objcopy", "-O", "binary", "-j", ".text", o.with_suffix(".o"), o.with_suffix(".bin"))
    return o.with_suffix(".bin").read_bytes()


def words(v, n): return [int(v) >> 32 * i & 0xFFFFFFFF for i in range(n)]


class List:
    def __init__(s, r=None): s.e, s.r = [], r
    def do(s, what, a=0, v=0): s.e.append((what, a, v & 0xFFFFFFFF)); return s
    def put(s, base, w):                                                # a command: the last word starts it, the others come in any order
        i = list(range(len(w) - 1))
        if s.r is not None: s.r.shuffle(i)
        for k in i: s.do(W, base + 4 * k, w[k])
        return s.do(W, base + 4 * (len(w) - 1), w[-1])
    def move(s, **f): return s.put(MOVE, words(F.R.pack("vec_move", op=2, **{k: int(v) for k, v in f.items()}), 8))
    def norm(s, **f): return s.put(NORM, words(F.R.pack("vec_norm", op=1, **{k: int(v) for k, v in f.items()}), 9))
    def event(s, w): return s.put(EVENT, w)
    def route(s, scores, bias, n, res): return s.put(ROUTE, [scores | bias << 16, n - 1 | res << 16])
    def sum(s, r, lines, a, step, mask): return s.put(SUM, [r | lines - 1 << 16, a | step << 16, mask])
    def wait(s, *what):
        for a in what or (MOVES, NORMS, ROUTES, SUMS): s.do(WAIT, a)
        return s
    def bytes(s): return np.array([x for e in s.e + [(0, 0, 0)] for x in e], "<u4").view(np.uint8)


def shape(z, u): return z.x | z.y << 4 | z.die << 9 | u << 10 | (2 << 12 | 1 << 15 | 3 << 18 | 2 << 21 if z.demo else 2 << 12 | 1 << 14 | 3 << 15 | 1 << 17 | 6 << 18 | 4 << 21) | 1 << 24


def interpreter(sc):
    def unit_sum(m, w):
        r, lines, a, step = w[0] & 2047, (w[0] >> 16 & 511) + 1, w[1] & 2047, w[1] >> 16 & 2047
        r, a, step = r >> 2, a >> 2, step >> 2
        wide = lambda q: np.where(q & 0x7F80, q.astype(np.uint32) << 16, 0).astype("<u4").view("<f4")
        for l in range(lines):
            if r + l > 511: raise ValueError("sum")
            x = wide(m[256 * (r + l):256 * (r + l) + 256].copy().view("<u2")).copy()
            for i in range(32):
                if not w[2] >> i & 1: continue
                q = a + l + i * step
                if q > 511: raise ValueError("sum")
                with np.errstate(over="ignore", invalid="ignore"): x = x + wide(m[256 * q:256 * q + 256].copy().view("<u2"))
                x = np.where(np.abs(x) < np.float32(2.0**-126), np.float32(0), np.where(np.isinf(x), np.copysign(np.finfo("<f4").max, x), x)).astype("<f4")
            b = x.view("<u4").astype(np.int64)
            c = (b >> 16) + (((b & 0xFFFF) > 0x8000) | (((b & 0xFFFF) == 0x8000) & (b >> 16 & 1 == 1)))
            c = np.where(c >> 7 & 255 == 255, c & 0x8000 | 0x7F7F, c)
            m[256 * (r + l):256 * (r + l) + 256] = c.astype("<u2").view(np.uint8)

    def run(sc, e, u, f):
        m, a, win = sc.ram[u], f["args"] >> 96 & 0xFFFFFFFF, {}
        rec = F.R.pack("vec_run", **{k: v for k, v in f.items()})
        def write(p, v, n=4):
            if p < F.RAM_N: m[p:p + n] = np.array([v], "<u4").view(np.uint8)[:n]; return
            win[p - MAP] = v
            go = lambda base, n: sum(win.get(base + 4 * i, 0) << 32 * i for i in range(n))
            try:
                if p == MOVE + 0x1C: q = go(0, 8); sc.vec_move(e, u, {n: F.take(q, F.REC["vec_move"], n) for n in F.REC["vec_move"]})
                elif p == NORM + 0x20: q = go(0x40, 9); sc.vec_norm(e, u, {n: F.take(q, F.REC["vec_norm"], n) for n in F.REC["vec_norm"]})
                elif p == EVENT + 0x3C: e.event.append(go(0x80, 16).to_bytes(64, "little"))
                elif p == SUM + 8: unit_sum(m, [win[0x150], win[0x154], v])
                elif p == ROUTE + 4:
                    lg, bi, n, to = 64 * (win[0x140] & 2047), 64 * (win[0x140] >> 16 & 2047), (v & 2047) + 1, 64 * (v >> 16 & 2047)
                    if n > 384 or lg + 2 * n > F.RAM_N or bi + 4 * n > F.RAM_N: raise ValueError("route")
                    x, y = m[lg:lg + 2 * n].copy().view("<u2").astype(np.int64), m[bi:bi + 4 * n].copy().view("<u4").astype(np.int64) & 0xFFFFFF
                    pick, gate = V.route(V.from_bf16(x)[None], (y ^ 0x800000) - 0x800000, 4)
                    m[to:to + 16] = np.array([int(gate[0, i]) | int(pick[0, i]) << 16 | i << 27 for i in range(4)], "<u4").view(np.uint8)
            except ValueError as x: e.refused = [*getattr(e, "refused", []), str(x)]     # this command does nothing, the program goes on
        while True:
            what, p, v = (int(x) for x in m[a:a + 12].copy().view("<u4"))
            a += 12
            if what == W: write(p, v)
            elif what == HALF and p < F.RAM_N: write(p, v, 2)
            elif what == COPY:
                q = shape(sc.z, u) if p == SHAPE else rec >> 8 * (p - RECORD) & 0xFFFFFFFF if RECORD <= p < RECORD + 64 else int(sc.tab[p - TABLE >> 2]) if TABLE <= p < TABLE + 2048 else int(m[p:p + 4].copy().view("<u4")[0]) if p < F.RAM_N else None
                if q is None: return                                    # a place that does not exist: the program is over
                write(v, q)
            elif what not in (WAIT, UNTIL): return
        # what is still open when the program ends is done before the ADD: nothing to do here
    for p in getattr(sc, "test_code", []): sc.programs[p] = run
    return run


def room(r, n, align=1, lo=0, hi=512):
    """place for n words of 256 bytes"""
    return lo + int(r.integers(0, (hi - lo - n) // align + 1)) * align


class Maker:
    """random commands for one cluster. Words 0 .. 239: BF16 numbers; 240 .. 255: gains (never written); 256 .. 479: anything; 480 .. 511: program and lists (never written)"""

    def __init__(s, sc, u, base):
        s.sc, s.r, s.u, s.z, s.base = sc, sc.r, u, sc.z, base
        s.open = []

    def clash(s, rd, wr): return any(rd & b or wr & a or wr & b for a, b in s.open)

    def one(s, l):
        r, z = s.r, s.z
        kind = r.choice(["sum", "route", "norm", "load", "store", "act", "cho", "event", "poke", "copy"], p=[.2, .15, .15, .15, .12, .04, .03, .04, .08, .04])
        rd, wr = set(), set()
        R = lambda at, n: set(range(at, at + n))
        if kind == "sum":
            lines, n = int(r.integers(1, 9)), int(r.integers(1, 33)) if r.random() < .3 else int(r.integers(1, 6))
            step = int(r.integers(0, min(16, (239 - lines) // max(n - 1, 1)) + 1))
            a = room(r, lines + (n - 1) * step, hi=240)
            at = room(r, lines, hi=240)
            mask = int(r.integers(0, 1 << n)) if r.random() < .7 else (1 << n) - 1
            rd, wr = set().union(*(R(a + i * step, lines) for i in range(n))), R(at, lines)
            if rd & wr: return False
            go = lambda: l.sum(4 * at, lines, 4 * a, 4 * step, mask)
        elif kind == "route":
            n = int(r.integers(4, (40 if z.demo else 384) + 1))
            lg, bi = int(r.integers(0, 960 - (2 * n + 63) // 64 + 1)), int(r.integers(0, 960 - (4 * n + 63) // 64 + 1))
            to = int(r.integers(1024, 1920))
            rd, wr = R(lg // 4, (lg * 64 + 2 * n - 1) // 256 - lg // 4 + 1) | R(bi // 4, (bi * 64 + 4 * n - 1) // 256 - bi // 4 + 1), {to // 4}
            go = lambda: l.route(lg, bi, n, to)
        elif kind == "norm":
            beats, vecs = int(r.integers(1, 40)), int(r.integers(1, 7))
            n = 8 * beats * vecs
            if 2 * n > 60 * 256: return False
            rope, f4 = int(beats >= 8 and r.random() < .5), int(beats % 2 == 0 and r.random() < .5)
            e8 = 1 if not f4 else int(r.integers(0, 2))
            src, d8, d4 = int(r.integers(0, 960 - (2 * n + 63) // 64 + 1)), int(r.integers(1024, 1920 - (n + 63) // 64 + 1)), 2 * int(r.integers(512, (1920 - 2 * ((n + 127) // 128)) // 2 + 1))
            same = int(r.random() < .5)
            need = 2 * 8 * beats * (1 if same else vecs)
            gain = (960 * 64 + int(r.integers(0, (4096 - need) // 16 + 1)) * 16) // 16 if need <= 4096 else None
            if gain is None: return False
            rd = R(src // 4, (src * 64 + 2 * n - 1) // 256 - src // 4 + 1)
            w8, w4 = R(d8 // 4, (d8 * 64 + n - 1) // 256 - d8 // 4 + 1) if e8 else set(), R(d4 // 4, (d4 * 64 + (n + 127) // 128 * 128 - 1) // 256 - d4 // 4 + 1) if f4 else set()
            if w8 & w4: return False
            wr = w8 | w4
            pos, dep, ex = int(r.integers(0, 1 << 20)), V.deps_code(8 * beats * 10.0 ** r.uniform(-12, 0)) if r.random() < .5 else (0, 0), int(r.integers(-20, 21)) if r.random() < .3 and not s.sc.wild else 0      # the exponent must stay between 1 and 254
            go = lambda: l.norm(cmd=command(beats, vecs, plain=int(r.random() < .2), rope=rope, pos=pos, e4m3=e8, fp4=f4, gain=gain, same=same, deps=dep), fset=int(r.integers(0, 2)), src=src, dst8=d8, dst4=d4, exp=ex & 63)
        elif kind in ("load", "store"):
            w, n = int(r.integers(1, 9)), int(r.integers(1, 5))
            conv = int(r.integers(0, 3)) if kind == "load" and r.random() < .3 else 0
            wide = 2 * w if conv else w
            rstep = int(r.integers(wide, wide + 5))
            at = room(r, (n - 1) * rstep + wide, lo=256, hi=480) if kind == "load" else room(r, (n - 1) * rstep + wide, hi=480)
            stride = 16 * int(r.integers(0, 50)) if conv else int(r.integers(w, 200))
            half = int(r.integers(0, z.halves))
            a = s.base + int(r.integers(0, 1 << 16)) + (1 << 18 if kind == "store" else 0)
            if conv: a = a >> 4 << 4 | int(r.integers(2 if conv == 1 else 1, 17 - w))
            word = set().union(*(R(at + i * rstep, wide) for i in range(n)))
            mem = {("m", half, a + i * stride + j >> 4) for i in range(n) for j in range(w)}
            rd, wr = (mem, word) if kind == "load" else (word, mem)
            where = int(r.integers(0, 3)) if kind == "store" and z.dies == 2 else 0
            go = lambda: l.move(dir=int(kind == "store"), where=where, conv=conv, half=half, addr=4 * a, words1=w - 1, lines1=n - 1, stride=4 * stride, ram=4 * at, rstep=4 * rstep)
        elif kind in ("act", "cho"):
            two = 2 if kind == "act" else 1
            w, n = int(r.integers(1, 17 if two == 2 else 5)), int(r.integers(1, 4))
            rstep = two * int(r.integers(0, w + 3))
            at = two * int(r.integers(0, (1920 - (n - 1) * rstep - two * w) // two + 1))
            rd = set().union(*(R((at + i * rstep) // 4, (at + i * rstep + two * w - 1) // 4 - (at + i * rstep) // 4 + 1) for i in range(n)))
            f = dict(dir=2 if two == 2 else 3, where=int(r.integers(0, 3)) if z.dies == 2 else 0, addr=int(r.integers(0, (1 << 17) - 1200)) if two == 2 else int(r.integers(0, 2)), words1=w - 1, lines1=n - 1, stride=int(r.integers(0, 300)) if two == 2 else 0, ram=at, rstep=rstep)
            go = lambda: l.move(**f)
        elif kind == "event":
            w = [int(x) for x in r.integers(0, 1 << 32, 16)]
            go = lambda: l.event(w)
        elif kind == "poke":
            a, v, h = int(r.integers(256 * 64, 480 * 64)) * 4, int(r.integers(0, 1 << 32)), r.random() < .4
            wr = {a >> 8}
            go = lambda: l.do(HALF if h else W, a + 2 * int(h and r.random() < .5), v & 0xFFFF if h else v)
        else:
            a = int(r.integers(256 * 64, 480 * 64)) * 4
            p = [SHAPE, RECORD + 4 * int(r.integers(4, 16)), TABLE + 4 * int(r.integers(0, 32)) + 0x400 * int(r.integers(0, z.halves)), int(r.integers(0, 480 * 64)) * 4][int(r.integers(0, 4))]
            wr = {a >> 8}
            if p < F.RAM_N: rd = {p >> 8}
            go = lambda: l.do(COPY, p, a)
        if s.clash(rd, wr):
            l.wait()
            s.open = []
        go()
        s.open.append((rd, wr))
        return True


def prepare(z, seed, lists, noise=True, base=None):
    """RAM of every cluster by one load: numbers, gains, bytes, the program and the lists (one list of List per cluster); -> scene, lanes, entry point, places of the lists"""
    sc = F.Scene(z, seed)
    r = sc.r
    prog = code()
    base = int(r.integers(1 << 21, 1 << 22)) if base is None else base
    entry, at = 480 * 256, []
    sc.wild = r.random() < .5
    lists = lists(sc, base) if callable(lists) else lists
    for u in range(z.clusters):
        b = r.integers(0, 256, F.RAM_N, np.uint8)
        x = runs.numbers(r, 240 * 128, sc.wild)
        k = r.random(x.shape) < .3                                      # near relatives of what stands some lines before: sums that cancel
        y = np.concatenate([x[:128 * 7], x[:-128 * 7]])
        x = np.where(k, runs.near(r, y), x)
        b[:240 * 256] = x.astype("<u2").view(np.uint8)
        b[240 * 256:256 * 256] = V.fp16_code((1 + r.normal(0, .2, 2048)) * 16.0).astype("<u2").view(np.uint8)
        b[entry:entry + len(prog)] = np.frombuffer(prog, np.uint8)
        p, places = entry + 256, []
        for l in lists[u]:
            q = l.bytes()
            assert p + len(q) <= F.RAM_N, "the lists are too long"
            b[p:p + len(q)] = q
            places.append(p)
            p += len(q)
        at.append(places)
        a = base + (1 << 20) + 512 * u
        sc.set(z.die, 0, 4 * a, b)
        sc.at_image = [*getattr(sc, "at_image", []), a]
    sc.begin()
    sc.test_code = [entry]
    interpreter(sc)
    for i in range(2): sc.frequencies(i, frequencies(r, 10000.0 if i == 0 else 5e6))
    for h in range(z.halves):
        for i in range(32): sc.write(0x400 + 0x400 * h + 4 * i, int(r.integers(0, 1 << 32)))
    q = Lanes(sc)
    for u in range(z.clusters): sc.record("vec_move", unit=u, addr=4 * sc.at_image[u], words1=511, **q.place(u, (set(), ram(u, 0, 512))), **q.add(u), refuse=False)
    return sc, q, entry, at


def units(z, seed, n=4, size=22):
    """n lists of random commands per cluster"""
    made = []
    def lists(sc, base):
        out = []
        for u in range(z.clusters):
            m, k = Maker(sc, u, base + u * (1 << 23)), []
            for _ in range(n):
                l, c = List(sc.r), 0
                while c < size and len(l.e) < 7600 // 12 // n - 25:      # what fits behind the program
                    c += m.one(l)
                m.open = []                                             # the record ends when everything is done, whatever is still open
                k.append(l)
            out.append(k)
            made.append(k)
        return out
    sc, q, entry, at = prepare(z, seed, lists)
    r = sc.r
    for i in range(n):
        for u in range(z.clusters):
            sc.record("vec_run", unit=u, prog=entry, args=int(at[u][i]) << 96 | int(r.integers(0, 1 << 48)), tag=i, **q.place(u, (ram(u, 0, 512), ram(u, 0, 512))), **q.add(u), refuse=False)
    q.finish(int(r.integers(1 << 24, 1 << 25)))
    sc.read(0x104, 0, "errors")
    for u in range(z.clusters): sc.read(0x124 + 4 * u, None, f"cycles {u}")
    return sc, dict(still=20000000)


E = dict(OP=0, MOVE=1, NORM=2, ROUTE=3, ADDR=4, TRAP=5, RUN_TIME=6, MOVE_TIME=7, QUEUE=8, PACKET=9, REG=10, BAD=11, FAIL=12, SUM=13)      # bits of the register ERRORS, 16 + cluster beside them


def good_list(sc, u, base, r):
    """a list that uses every unit once and ends well"""
    m, l = Maker(sc, u, base), List(r)
    c = 0
    while c < 8: c += m.one(l)
    return l


def wrong(z, seed, only=None):
    """everything that a record or a program may do wrong, one after the other; after each: the right error bit, the ADD, and a right program that finds a tile that works"""
    sc = F.Scene(z, seed)                                               # only for its numbers; the real scene comes from prepare()
    r = np.random.default_rng(seed + 1000)
    free = 0x10000                                                      # a word in the RAM that lists may use
    small = lambda **f: dict(dict(dir=0, addr=4 << 20, words1=0, lines1=0, ram=1024), **f)
    norm = lambda beats=16, vecs=1, dst8=1200, dst4=1400, src=0, fset=0, **k: dict(cmd=command(beats, vecs, **k), src=src, dst8=dst8, dst4=dst4, fset=fset)
    C = z.clusters
    LG = 9 if z.demo else 12
    recs = [                                                            # records that are not allowed: name, error bit, record
        ("op 3", "OP", dict(kind="vec_move", op=3)),
        ("no such cluster", "OP", dict(kind="vec_run", unit=C if C < 4 else 3, prog=0)),
        ("cluster 3", "OP", dict(kind="vec_norm", unit=3, **norm())),
        ("load behind the end of the RAM", "MOVE", dict(kind="vec_move", **small(words1=1, ram=2044))),
        ("last line behind the end", "MOVE", dict(kind="vec_move", **small(words1=0, lines1=4, ram=1024, rstep=256, stride=4))),
        ("4,096 lines, far behind the end", "MOVE", dict(kind="vec_move", **small(lines1=4095, rstep=2044, ram=2044))),
        ("load from both dies", "MOVE", dict(kind="vec_move", **small(where=1))),
        ("where 3", "MOVE", dict(kind="vec_move", **small(dir=1, where=3))),
        ("no whole word: address", "MOVE", dict(kind="vec_move", **small(addr=(4 << 20) + 2))),
        ("no whole word: stride", "MOVE", dict(kind="vec_move", **small(lines1=1, stride=6, rstep=4))),
        ("no whole word: RAM", "MOVE", dict(kind="vec_move", **small(dir=1, ram=1023))),
        ("no whole word: step in the RAM", "MOVE", dict(kind="vec_move", **small(lines1=1, stride=8, rstep=5))),
        ("conversion 3", "MOVE", dict(kind="vec_move", **small(conv=3, addr=(4 << 20) + 16))),
        ("store with conversion", "MOVE", dict(kind="vec_move", **small(dir=1, conv=1, addr=(4 << 20) + 16))),
        ("conversion from a word of scales", "MOVE", dict(kind="vec_move", **small(conv=1, addr=(4 << 20) + 4))),
        ("conversion over the end of a block", "MOVE", dict(kind="vec_move", **small(conv=2, addr=(4 << 20) + 60, words1=1))),
        ("activations from an odd place", "MOVE", dict(kind="vec_move", **small(dir=2, ram=1025, addr=0))),
        ("choices behind the end", "MOVE", dict(kind="vec_move", **small(dir=3, words1=8, ram=2040, addr=0))),
        ("norm without a format", "NORM", dict(kind="vec_norm", **norm(e4m3=0, fp4=0))),
        ("norm: numbers in FP32", "NORM", dict(kind="vec_norm", **norm(bf16=0))),
        ("norm: numbers behind the end", "NORM", dict(kind="vec_norm", **norm(beats=64, vecs=8, src=2000))),
        ("norm: result behind the end", "NORM", dict(kind="vec_norm", **norm(beats=64, vecs=8, dst8=2000))),
        ("norm: activations behind the end", "NORM", dict(kind="vec_norm", **norm(beats=64, vecs=8, fp4=1, dst4=2030))),
        ("norm: activations of half a block", "NORM", dict(kind="vec_norm", **norm(beats=9, fp4=1))),
        ("norm: rotation of a short vector", "NORM", dict(kind="vec_norm", **norm(beats=4, rope=1))),
        ("norm: set 2 of the frequencies", "NORM", dict(kind="vec_norm", **norm(rope=1, fset=2))),
    ]
    L = lambda: List(r)
    lists = [                                                           # programs: name, error bit, list. A command that is not allowed does nothing, the program goes on; anything else ends it
        ("program: move behind the end", "MOVE", L().move(**small(words1=1, ram=2044)).event([seed + 5] * 16)),
        ("program: norm behind the end", "NORM", L().norm(**norm(beats=64, vecs=8, src=2000)).event([seed + 6] * 16)),
        ("program: router with too many experts", "ROUTE", L().route(0, 0, 41 if z.demo else 385, 1100).event([seed + 7] * 16)),
        ("program: scores behind the end", "ROUTE", L().route(2047, 0, 40, 1100).wait(ROUTES)),
        ("program: biases behind the end", "ROUTE", L().route(0, 2046, 40, 1100).wait(ROUTES)),
        ("program: sum: r behind the end", "SUM", L().sum(4 * 510, 3, 0, 0, 0).wait(SUMS).event([seed + 8] * 16)),
        ("program: sum: addend behind the end", "SUM", L().sum(4 * 100, 1, 4 * 200, 4 * 200, 5).wait(SUMS)),
        ("reads behind the RAM", "ADDR", L().do(COPY, 0x20000, free)),
        ("writes behind the RAM", "ADDR", L().do(W, 0x20000, 1)),
        ("reads where nothing is", "ADDR", L().do(COPY, 0x80000000, free)),
        ("reads a hole of the map", "ADDR", L().do(COPY, MAP + 0xDC, free)),
        ("reads a hole of the map 2", "ADDR", L().do(COPY, MAP + 0x14C, free)),
        ("writes behind the tables", "ADDR", L().do(W, MAP + 0xC00, 1)),
        ("writes the open moves", "ADDR", L().do(W, MOVES, 1)),
        ("writes SHAPE", "ADDR", L().do(W, SHAPE, 1)),
        ("writes the record", "ADDR", L().do(W, RECORD + 8, 1)),
        ("writes a table", "ADDR", L().do(W, TABLE, 1)),
        ("half a word to the map", "ADDR", L().do(HALF, MOVE, 1)),
        ("an instruction that does not exist", "TRAP", L().do(BAD)),
        ("FAIL", "FAIL", L().do(W, FAIL, 1)),
        ("a program without end", "RUN_TIME", L().do(SPIN, SHAPE)),
        ("a program without end that reads a table", "RUN_TIME", L().do(SPIN, TABLE + 16)),
        ("a program that waits for ever with open moves", "RUN_TIME", L().move(**small(dir=1, words1=7, ram=0)).do(WAIT, SHAPE)),
    ]
    if only: recs, lists = [x for x in recs if only in x[0]], [x for x in lists if only in x[0]]
    keep = {}
    def make(sc, base):
        keep["good"] = [good_list(sc, u, base + u * (1 << 23), sc.r) for u in range(C)]
        return [[keep["good"][u]] + [l for i, (_, _, l) in enumerate(lists) if i % C == u] for u in range(C)]
    sc, q, entry, at = prepare(z, seed, make)
    ctl = dict(add_xm=1 << z.ctl[0], add_ym=1 << z.ctl[1], add_cnt=DONE, add_val=1)
    told = 0
    sc.write(0x170, 20000)                                              # TIME_RUN
    sc.write(0x10C, 7 | z.ctl[0] << 8 | z.ctl[1] << 12)                 # ERR_ADD: every new error bit adds one to counter 7 of the controller
    n = 0
    def round_(name, bit, u, rec, **k):
        """the wrong record, its ADD, the errors; then the good list on the same cluster"""
        nonlocal n, told
        own = u if rec.get("unit", 0) < C and rec.get("op", 0) != 3 else None
        k0 = dict(rec); kind = k0.pop("kind"); k0.setdefault("unit", u)
        for i in range(C): q.close(i)                                   # nobody else works at this time
        cond = q.place(u, (ram(u, 0, 512), ram(u, 0, 512)))
        e = sc.record(kind, **k0, **cond, **ctl, **k)
        e.name = name
        n += 1; told += 1
        sc.error_adds.append((0, 1 << z.ctl[0], 1 << z.ctl[1], 7, 1))
        sc.wait_count(DONE, n)
        sc.wait_count(7, told)
        sc.read(0x104, 1 << E[bit] | (0 if own is None else 1 << 16 + own), f"errors after: {name}")
        sc.write(0x104, 0xFFFFFFFF)
        sc.read(0x104, 0, f"errors cleared after: {name}")
        sc.record("vec_run", unit=u, prog=entry, args=int(at[u][0]) << 96, **q.place(u, (ram(u, 0, 512), ram(u, 0, 512))), **q.add(u), refuse=False)
    for i, (name, bit, rec) in enumerate(recs): round_(name, bit, i % C, rec, refuse=True)
    seen = [0] * C
    for i, (name, bit, l) in enumerate(lists):
        u = i % C
        seen[u] += 1
        round_(name, bit, u, dict(kind="vec_run", prog=entry, args=int(at[u][seen[u]]) << 96), refuse=False)
        sc.eff[-2].stops = True
    q.finish(int(r.integers(1 << 24, 1 << 25)))
    sc.read(0x104, 0, "errors at the end")
    return sc, dict(still=200000)


def killed(z, seed, rounds=12):
    """programs that run into TIME_RUN while they read the request tables, register reads of the tables at the same time; after every round a program that has to read a table and to end well"""
    lists = [[List().do(SPIN, TABLE + 4 * int(i)), List().do(COPY, TABLE + 4 * int(i), 0x10000).do(COPY, TABLE + 4 * int(i) + 4, 0x10004).event([0xE0 + u] * 16)] for u, i in zip(range(z.clusters), (1, 5, 9))]
    sc, q, entry, at = prepare(z, seed, lists)
    r = sc.r
    ctl = dict(add_xm=1 << z.ctl[0], add_ym=1 << z.ctl[1], add_cnt=DONE, add_val=1)
    n = 0
    for k in range(rounds):
        sc.write(0x170, int(r.integers(300, 420)))
        for u in range(z.clusters):
            q.close(u)
            sc.record("vec_run", unit=u, prog=entry, args=int(at[u][0]) << 96, **q.place(u, (ram(u, 0, 512), ram(u, 0, 512))), **ctl, refuse=False)
            n += 1
        for _ in range(int(r.integers(2, 9))): i = int(r.integers(0, 32)); sc.read(0x400 + 4 * i, int(sc.tab[i]), "table while programs read it")
        sc.wait_count(DONE, n)
        sc.read(0x104, 1 << E["RUN_TIME"] | (1 << z.clusters) - 1 << 16, "errors of a round")
        sc.write(0x104, 0xFFFFFFFF)
        sc.write(0x170, 20000)
        for u in range(z.clusters):
            sc.record("vec_run", unit=u, prog=entry, args=int(at[u][1]) << 96, **q.place(u, (ram(u, 0, 512), ram(u, 0, 512))), **ctl, refuse=False)
            n += 1
        sc.wait_count(DONE, n)
        sc.read(0x104, 0, "errors after the good program")
    q.finish(int(r.integers(1 << 24, 1 << 25)))
    return sc, dict(still=100000)


def odd(z, seed):
    """the rest: HOLD, a full queue, two readers, packets and words nobody waits for, bad packets, registers that do not exist, a reset in the middle"""
    marks = lambda u: [List().do(COPY, SHAPE, 0x10000 + 4 * i).event([0xA0 + 16 * u + i] * 16) for i in range(3)]
    sc, q, entry, at = prepare(z, seed, [marks(u) for u in range(z.clusters)])
    r = sc.r
    ctl = dict(add_xm=1 << z.ctl[0], add_ym=1 << z.ctl[1], add_cnt=DONE, add_val=1)
    n = 0
    def errors(bits, name): sc.sleep(400); sc.read(0x104, bits, name); sc.write(0x104, 0xFFFFFFFF)
    for u in range(z.clusters): q.close(u)
    run = lambda i, u=0: sc.record("vec_run", unit=u, prog=entry, args=int(at[u][i]) << 96, wait_cnt=OWN[u], wait_val=q.ends[u][-1] & 0xFFFF, **ctl, refuse=False)
    sc.wait_count(0, 0)
    sc.read(0x100, 2 | 1 << 8 | z.x << 16 | z.y << 20 | z.die << 25 | z.clusters << 28, "ID")
    # registers
    sc.read(0x180, None, "place of the routers")
    errors(0, "nothing wrong so far")
    sc.write(0x1000, 5); errors(1 << E["REG"], "write to a register that does not exist")
    sc.write(0x40000 + z.clusters * 0x20000, 5); errors(1 << E["REG"], "write behind the RAM of the last cluster")
    for s in (1, 2, 4, 8, 6, 15):                                       # parts of a word in the RAM and in the tables
        a, v = 0x40000 + 0x11000 + 4 * int(r.integers(0, 64)), int(r.integers(0, 1 << 32))
        sc.write(a, 0x55AA33CC); sc.write(a, v, strobe=s)
        sc.read(a, sum((v if s >> i & 1 else 0x55AA33CC) & 255 << 8 * i for i in range(4)), "parts of a word in the RAM")
        sc.write(0x400, 0x0F1E2D3C); sc.write(0x400, v, strobe=s)
        sc.read(0x400, sum((v if s >> i & 1 else 0x0F1E2D3C) & 255 << 8 * i for i in range(4)), "parts of a word in a table")
    sc.write(0x400, 0)
    for u in range(z.clusters):
        for _ in range(5): a, v = 0x40000 + 0x20000 * u + 0x11000 + 4 * int(r.integers(0, 4096)), int(r.integers(0, 1 << 32)); sc.write(a, v); sc.read(a, v, "RAM")
    for a, v in ((0x170, 12345), (0x174, 54321), (0x108, 1), (0x108, 0), (0x10C, 0x3083B), (0x10C, 0), (0x130, 77), (0x4, 65535)): sc.write(a, v); sc.read(a, v, f"register {a:x}")
    sc.write(0x4, q.sum[0]); sc.write(0x170, 1 << 24); sc.write(0x174, 1 << 20)
    errors(0, "after the registers")
    # packets and words nobody waits for
    sc.step(F.S_PKT, 0, pkt=sc.packet("ACK", F.put(F.ADDR["ACK"], place=64 + 4 * (z.x - 1), what=0, y=z.rows[0][0], x=1))); errors(1 << E["PACKET"], "ACK nobody waits for: own die")
    sc.step(F.S_PKT, 0, pkt=sc.packet("ACK", F.put(F.ADDR["ACK"], place=5, what=1))); errors(1 << E["PACKET"], "ACK nobody waits for: other die")
    sc.step(F.S_PKT, 0, pkt=sc.packet("ACK", F.put(F.ADDR["ACK"], what=2, queue=3, y=z.eng[0]))); errors(1 << E["PACKET"], "ACK nobody waits for: choices")
    sc.step(F.S_PKT, 0, pkt=sc.packet("ACK", F.put(F.ADDR["ACK"], what=2, queue=0))); errors(1 << E["PACKET"], "ACK nobody waits for: event")
    sc.step(F.S_PKT, 0, pkt=sc.packet("CHO", 0, 1)); errors(1 << E["PACKET"], "choices for a vector tile")
    sc.step(F.S_WORD, 3 << 11 | 7, F.SEC["VEC"]); errors(1 << E["PACKET"], "word nobody has asked for")
    sc.step(F.S_WORD, 3 << 9 | 7, F.SEC["VEC"]); errors(1 << E["PACKET"], "word for cluster 3")
    sc.step(F.S_WORD, 7, F.SEC["HWR"]); errors(1 << E["PACKET"], "word of another kind")
    # HOLD: nothing starts; 16 records wait, the 17th is lost
    sc.write(0x108, 1)
    sc.sleep(50)
    for i in range(16): run(i % 3, i % z.clusters); n += 1
    sc.sleep(2000)
    sc.read(0x114, None, "records before")
    sc.write(0x108, 0)
    sc.wait_count(DONE, n)
    errors(0, "after HOLD")
    q.finish(int(r.integers(1 << 24, 1 << 25)))
    sc.read(0x104, 0, "errors at the end")
    return sc, dict(still=100000)
