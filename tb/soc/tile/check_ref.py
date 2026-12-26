#!/usr/bin/env python3
"""Is the reference of this bench right? tile_ref.py against formulas and roundings that somebody else has written, then the same with mistakes planted in tile_ref.py: every one has to show.

  python tb/soc/tile/check_ref.py            compare, then plant mistakes
Shares and addresses: tb/soc/ref/shares.py (written from the same text by another hand). Rounding: the nearest of all numbers of the format, found with fractions, and tb/vec/ref.py. Forms: every tile of both dies."""
import bisect
import sys
import types
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(ROOT / "tb/soc/ref")]
import shares as S                                                      # noqa: E402
import tile_ref                                                         # noqa: E402

SIZE = {n: S.Size(z.die, z.vt, z.half, 2, z.cols, len(z.tile_y[0]), 16, z.port_lg) for n, z in tile_ref.SHAPES.items()}


def tiles(t, z): return [(d, h, c, p) for d in range(1 << z.die) for h in range(1 << z.half) for c in range(z.cols) for p in range(len(z.tile_y[0]))]


def random_matrix(rng, z):
    own = int(z.die and rng.random() < 0.4)
    gx = int(rng.integers(0, z.cols.bit_length()))
    gy = int(rng.integers(0, len(z.tile_y[0]).bit_length()))
    e4 = int(rng.random() < 0.3)
    size = 1 if e4 else 2
    line = int(rng.choice([1, 2, 4, 8, 28, 64]))                        # units of a share
    N = 1 << gx + gy
    beats = int(rng.choice([1, 2, 3, 4, 5, 16, 36, 40, 112, 128]))
    if line * beats > 256:
        line = 4
    outs = line * 64 // size
    step = beats if beats <= 2 else -(-beats // 4) * 4 * int(rng.integers(1, 3))
    F = N * (2 if own else 1 << z.die + z.half)
    return dict(gx=gx, gy=gy, e4=e4, both=int(rng.random() < 0.3), own=own, sfirst=int(rng.integers(-8, 9)) & 255, slast=int(rng.integers(0, 16 if not own else 8)), base=int(rng.integers(0, 1 << 24)) << 6, beats1=beats - 1,
                bstep=-(-outs * beats // 64) + int(rng.integers(0, 3)), outs=outs, rexp=0, xshare=int(rng.choice([0, 0, step * 4])), xbase=int(rng.integers(0, 1 << 27)) * 4, xstep=step,
                tstep=line if line < 4 else line * F, lstep=line * (1 << 10) if line < 4 else line, dest=int(rng.integers(0, 1 << 27)) * 4, wconv=0, tag=int(rng.integers(256)), bank=0, keep=0)


def random_attention(rng, z):
    rows = z.rows
    Hg = int(rng.choice([rows, rows // 2, rows // 4]))
    glg = int(rng.integers(0, 3))
    q = int(rng.integers(1, 9))
    gx = int(rng.integers(0, z.cols.bit_length()))
    gy = int(rng.integers(0, len(z.tile_y[0]).bit_length()))
    while 1 << gx + gy < q:
        q = max(1, q // 2)
    e4 = int(rng.random() < 0.5)
    heads = Hg << glg
    return dict(gx=gx, gy=gy, e4=e4, both=int(rng.random() < 0.3), chains=0, srca=1, chosen=1, causal=1, q1=q - 1, glg=glg, tg1=q - 1, p1=0, hg1=Hg - 1, koff=int(rng.integers(0, 500)), kstep=int(rng.integers(1, 9)), beats1=3, kesize=4, voff=1,
                lgstep=int(rng.integers(0, 9)), outs=192, nfirst=int(rng.integers(-20, 70)) & 65535, rexp=0, qbase=int(rng.integers(0, 1 << 27)) * 4, qstep=4 * heads, listep=int(rng.integers(1, 99)), list=int(rng.integers(0, 1 << 28)), top=5, unit=4,
                tstep=8 * heads, lstep=0, dest=int(rng.integers(0, 1 << 27)) * 4, tag=0, bank=0, keep=0)


def words(z, sz, die_half_units):
    """Places of shares.py (die, half, unit) -> set of (die, half, port, word) through its own port formula"""
    a = np.unique(np.asarray(die_half_units).ravel() >> 2)
    d, h, w = a >> 30, a >> 29 & 1, a & (1 << 29) - 1
    b = w >> 4
    return set(zip(d.tolist(), h.tolist(), S.port(sz, b).tolist(), (S.place(sz, b) << 4 | w & 15).tolist()))


def compare_shares(t, n, seed=1):
    """n random records per shape: everything that a tile reads and writes"""
    rng = np.random.default_rng(seed)
    work = 0
    for name, z in t.SHAPES.items():
        sz = SIZE[name]
        all_tiles = tiles(t, z)
        for i in range(n):
            f = random_matrix(rng, z)
            rec = t.Rec("tile_mat", **{**f, "sfirst": t.signed(f["sfirst"], 8)})
            m = S.mat(sz, f)
            on = {}
            for k, x in enumerate(m["tile"].tolist()):
                on.setdefault(x, []).append(k)
            for k in rng.permutation(len(all_tiles))[:4].tolist():
                d, h, c, p = all_tiles[k]
                me = t.Tile(d, h, c, p)
                j = t.plan(z, me, rec, None)
                assert j.idle == (k not in on), ("idle", name, me, f)
                if j.idle:
                    continue
                work += 1
                rows = np.array(on[k])
                assert [t.token_of_row(z, me, rec, j.mat["s"], r) for r in range(z.rows)] == m["T"][rows].tolist(), ("tokens of the rows", name, me, f)
                got = {(d,) + q for q, r in j.reads.items() if r.what == "operand"}
                want = words(z, sz, S.mat_in(sz, f, m, rows))
                assert got == want, ("operands", name, me, f)
                first, blocks = S.mat_weights(sz, f)
                b = np.arange(blocks) + first[m["mi"][rows[0]]] & (1 << 25) - 1
                want = {(h, int(q), int(w) * 16 + i) for q, w in zip(S.port(sz, b), S.place(sz, b)) for i in range(16)}
                assert {q for q, r in j.reads.items() if r.what == "weight"} == want, ("weights", name, me, f)
                g = next(r.group for r in j.reads.values() if r.what == "weight")
                assert g.members == m["working"], ("members of a weight group", g.members, m["working"], f)
                # who writes what
                out = {}
                size = 1 if f["e4"] else 2
                for r in range(z.rows):
                    for place in t.targets(z, me, j, r):
                        t._store(z, out, *place, bytes(f["outs"] * size), r)
                a = S.mat_out(sz, f, m, rows)[0]
                assert set(out) == words(z, sz, a), ("results", name, me, f)
        for i in range(n):
            f = random_attention(rng, z)
            table = [t.Request(base=int(rng.integers(1 << 25)), len=int(rng.integers(0, 60)), live=int(rng.random() < 0.8), cap=int(rng.integers(1, 99))) for _ in range(64)]
            live = {(d, h): {r for r in range(64) if table[r].live} for d in range(1 << z.die) for h in range(1 << z.half)}
            rec = t.Rec("tile_att", **{**f, "nfirst": t.signed(f["nfirst"], 16)})
            a = S.att(sz, f, live)
            for k in rng.permutation(len(all_tiles))[:4].tolist():
                d, h, c, p = all_tiles[k]
                me = t.Tile(d, h, c, p)
                j = t.plan(z, me, rec, table)
                rows = np.flatnonzero(a["tile"] == k)
                assert j.idle == (len(rows) == 0), ("idle attention", name, me, f)
                if j.idle:
                    continue
                work += 1
                assert [x for x in j.att["rows"]] == list(zip(a["j"][rows].tolist(), a["tau"][rows].tolist())), ("heads and tokens of the rows", name, me, f)
                got = {(d,) + q for q, r in j.reads.items() if r.what == "operand"}
                sub = {q: (x[rows] if isinstance(x, np.ndarray) and len(x) == len(a["tile"]) else x) for q, x in a.items()}
                assert got == words(z, sz, S.att_in(sz, f, sub)), ("queries", name, me, f)
                out = {}
                for r in range(len(j.att["rows"])):
                    for place in t.targets(z, me, j, r):
                        t._store(z, out, *place, bytes(64 * j.att["vb"]), r)
                a1 = S.att_out(sz, f, sub)[0]
                if f["both"]:                                           # shares.py does not look at `both` of an attention record
                    a1 = np.concatenate([a1, a1 ^ 1 << 32])
                assert set(out) == words(z, sz, a1), ("results of attention", name, me, f)
    return work


# ------------------------------------------------------------------------------------------------------------------------------- rounding
@lru_cache(4096)
def _grid_bf16(e):
    """BF16 numbers from 2^(e - 1) to 2^(e + 2), rising"""
    return [(Fraction(128 + m) * Fraction(2) ** (x - 7), (x + 127) << 7 | m) for x in (e - 1, e, e + 1) for m in range(128)]


def near(v, grid):
    """the numbers of the grid that are nearest to v: one, or two if v lies just between them"""
    i = bisect.bisect_left(grid, (v, 0))
    c = grid[max(0, i - 1):i + 2]
    d = min(abs(v - g) for g, _ in c)
    return [code for g, code in c if abs(v - g) == d]


def nearest(v, grid):
    c = near(v, grid)
    return c[0] if len(c) == 1 else next(x for x in c if x % 2 == 0)


def compare_rounding(t, n, seed=1):
    sys.path.insert(0, str(ROOT / "tb/vec"))
    vec = t._load("vec_ref_for_check", ROOT / "tb/vec/ref.py")
    rng = np.random.default_rng(seed)
    e4 = [(Fraction(int(t.A.E4M3[c]), 512), c) for c in range(0x7F)]
    cases = [0, 1, -1, 3, -3, (1 << 51) - 1, -(1 << 51), 1 << 50]
    for _ in range(n):
        bits = int(rng.integers(1, 52))
        v = int(rng.integers(1 << bits - 1, 1 << bits))
        if rng.random() < 0.6:                                          # few bits set: many of these lie just between two numbers
            v = 1 << bits - 1 | (int(rng.integers(0, 1 << 9)) << bits - 1 >> 9)
        cases.append(v if rng.random() < 0.5 else -v)
    ties = 0
    for v in cases:
        rexp = int(rng.integers(-32, 32))
        got = t.to_bf16(v, rexp - 18)
        f = Fraction(abs(v)) * Fraction(2) ** (rexp - 18)
        grid = _grid_bf16(f.numerator.bit_length() - f.denominator.bit_length()) if v else None
        want = 0 if v == 0 else (0x8000 if v < 0 else 0) | nearest(f, grid)
        assert got == want, ("BF16", v, rexp, hex(got), hex(want))
        assert got == int(vec.from_fixed(np.array([v]), 18, 8, rexp)[0]), ("BF16 against tb/vec", v, rexp)
        ties += v != 0 and len(near(f, grid)) > 1
        for exp in (rexp - 18, 18 - 18 - int(rng.integers(abs(v).bit_length() or 1, (abs(v).bit_length() or 1) + 13)) + 9):       # the second one falls into the range of E4M3
            got = t.to_e4m3(v, exp)
            f = Fraction(abs(v)) * Fraction(2) ** exp
            code = nearest(min(f, Fraction(448)), e4)
            want = code | (0x80 if v < 0 and code else 0)
            assert got == want, ("E4M3", v, exp, hex(got), hex(want))
    for v, exp, want in [(2 * k + 1, -10, k + (k & 1)) for k in range(9)] + [(1, -11, 0), (3, -11, 1), (5, -11, 1), (447, 0, 0x7E), (449, 0, 0x7E), (1, 60, 0x7E)]:       # just between two of the smallest numbers; the end of the range
        assert t.to_e4m3(v, exp) == want and t.to_e4m3(-v, exp) == (want | 0x80 if want else 0), ("small E4M3", v, exp)
    # what comes out of the attention: BF16 x 2^rexp
    for c in [0, 0x8000] + rng.integers(0x3000, 0x4F00, 200).tolist():
        val, ex = t.bf16_value(int(c))
        rexp = int(rng.integers(-32, 32))
        got = t.to_bf16(val, ex + rexp)
        assert got == (0 if c & 0x7FFF == 0 else c + (rexp << 7)), ("BF16 x 2^rexp", hex(c), rexp)
    return len(cases), ties


MISTAKES = [                                                            # (name, text in tile_ref.py, other text)
    ("order of the halves in the share", "fs = ((dies << z.half) + me.half) * N + mi", "fs = ((me.half << z.die) + dies) * N + mi"),
    ("number of the rectangle", "me.c // gx + z.cols // gx * (me.p // gy)", "me.c // gx * (len(z.tile_y[0]) // gy) + me.p // gy"),
    ("place in the rectangle", "me.c % gx + gx * (me.p % gy)", "me.c % gx * gy + me.p % gy"),
    ("last set", "s > rec[\"slast\"]", "s >= rec[\"slast\"]"),
    ("own: die bit", "((s << 1 | top) << 1 | me.die)", "((s << 1 | me.die) << 1 | top)"),
    ("line without the die", "((s << z.die | die) << z.vt | vt) << 2 | low      #", "(s << z.vt | vt) << 2 | low      #"),
    ("port formula", "r ^= 0b10011 << (i - 4)", "r ^= 0b11001 << (i - 4)"),
    ("place in the port", "return p, b >> k", "return p, b >> k + 1"),
    ("members counts all", "g = Group(\"weights\", len(must)", "g = Group(\"weights\", len(may)"),
    ("steps of the shares of weights", "(rec[\"base\"] >> 6) + mi * rec[\"bstep\"]", "(rec[\"base\"] >> 6) + fs * rec[\"bstep\"]"),
    ("operands: line", "rec[\"xbase\"] + v * rec[\"xstep\"]", "rec[\"xbase\"] + r * rec[\"xstep\"]"),
    ("both dies forgotten", "for die in ((0, 1) if rec[\"both\"] else (d,))]", "for die in (d,)]"),
    ("results in the die of the tile", "d = d if z.die else me.die", "d = me.die"),
    ("steps of the lines of results", "v * rec[\"tstep\"] + j.mat[\"fs\"] * rec[\"lstep\"]", "v * rec[\"lstep\"] + j.mat[\"fs\"] * rec[\"tstep\"]"),
    ("place of a head", "j.att[\"rows\"][r][0] * j.att[\"vb\"]", "r * j.att[\"vb\"]"),
    ("request of a chain", "rec[\"nfirst\"] + gn * S + k // Tg", "rec[\"nfirst\"] + gn + k // Tg"),
    ("dead request", "or not table[rho].live", ""),
    ("head of a row", "(g * Hg + r % Hg, k % Tg * Tc + r // Hg)", "(r % Hg, k % Tg * Tc + r // Hg)"),
    ("slot of a token", "(((s << z.die | die) << z.vt | vt) << z.half | half) << 2 | low", "(((s << z.die | die) << z.half | half) << z.vt | vt) << 2 | low"),
    ("length of the values", "size = rec[\"outs\"] * (1 if rec[\"e4\"] else 2)\n    vb", "size = rec[\"outs\"] * 2\n    vb"),
    ("rounding: ties up", "if rest > half or (rest == half and m & 1):", "if rest >= half:"),
    ("rounding: cut", "if rest > half or (rest == half and m & 1):", "if False:"),
    ("E4M3: ties of small numbers", "m += rest > half or (rest == half and m & 1)", "m += rest >= half"),
    ("E4M3: goes beyond 448", "min(code, 0x7E)", "min(code, 0x7F)"),
    ("minus zero", "return s | m if m else 0", "return s | m"),
    ("exponent of BF16", "ex = e + exp + 7 + 127", "ex = e + exp + 7 + 126"),
]


def mutated(old, new):
    src = (HERE / "tile_ref.py").read_text()
    assert src.count(old) >= 1, ("text not found", old)
    m = types.ModuleType("tile_ref_mutated")
    m.__file__ = str(HERE / "tile_ref.py")
    sys.modules["tile_ref_mutated"] = m
    exec(compile(src.replace(old, new), "tile_ref (with a mistake)", "exec"), m.__dict__)
    return m


def compare(t, n):
    return compare_shares(t, n), compare_rounding(t, 40 * n)


if __name__ == "__main__":
    (work, (cases, ties)) = compare(tile_ref, 40)
    print(f"tile_ref.py agrees with shares.py in {work} shares of random records on {len(tile_ref.SHAPES)} shapes, and in {cases} roundings, {ties} of them just between two BF16 numbers")
    missed = []
    for name, old, new in MISTAKES:
        try:
            compare(mutated(old, new), 12)
            missed.append(name)
            print("MISSED ", name)
        except (AssertionError, IndexError, KeyError) as e:
            print("found  ", name, "|", str(e.args[0][0] if e.args and isinstance(e.args[0], tuple) else type(e).__name__))
    print(f"{len(MISTAKES) - len(missed)} of {len(MISTAKES)} mistakes in the reference are found")
    sys.exit(bool(missed))
