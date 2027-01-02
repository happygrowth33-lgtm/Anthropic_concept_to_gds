"""Records of the attention tiles, played by the reference on a memory without contents: which units a tile reads and which it writes, against the formulas of shares.py. Works for one and two dies and for records of
the product, which the reference never plays with numbers.

  python tb/soc/ref/test_records.py [model ...]     env TILES (12 of every record), WAVES (1,2), CONTEXT (94144), LAYERS (3), COUNT (60 records at random)

Three sources: records at random on the chip and on the small die, all different records of the small tables, all different records of the product tables. Vector programs and engine records stand in fields.py."""
import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), os.environ.get("TOOLS", str(HERE.parents[2] / "tools/soc"))]
import numpy as np  # noqa: E402

import shares as S  # noqa: E402

BLOCK = 64


class Blank:
    """notes what is read; every number is a small one, so that lists name entries that are there"""

    def __init__(s, z):
        r = np.random.default_rng(5)
        s.read, s.table = [], {(d, h): [NS(base=int(4096 * (h * z.requests + k)), len=int(r.integers(1, 90000)), live=1, fbase=0, cap=112, acc=0) for k in range(z.requests)] for d in range(z.D) for h in range(z.H)}

    def get(s, d, h, a, n):
        s.read.append((d, h, int(a), int(n)))
        return s.show(a, n)

    @staticmethod
    def show(a, n): return ((np.arange(8 * int(a), 8 * int(a) + 8 * n, dtype=np.uint64) * np.uint64(2654435761) >> np.uint64(9)) % np.uint64(6000)).view(np.uint8)


class Flat:
    """a matrix of which only the shape counts"""

    def __init__(s, shape): s.shape = shape
    def __getitem__(s, a): return Flat(a.shape)
    def __matmul__(s, o): return np.zeros((s.shape[0], o.shape[1]))
    @property
    def T(s): return Flat(s.shape[::-1])


def units(a): return np.unique(np.concatenate([S.whole(d, h, np.arange(u, u + n)) for d, h, u, n in a])) if a else np.zeros(0, S.I)


def play(ref, z, kind, f, node):
    """-> units read, units written (with repeats) of one tile"""
    m = Blank(z)
    p = object.__new__(ref.Play)
    p.t, p.z, p.m, p.trace, p.out, p.no, p.step, p.at = NS(q=8), z, m, False, [], 0, 0, node.id
    p.log = NS(reads=[], writes=[])
    getattr(ref.Play, kind)(p, node, f)
    return units(m.read), np.concatenate([S.whole(d, h, np.arange(a, a + len(b) // 64)) for d, h, a, b in p.out] or [np.zeros(0, S.I)]), m


def expect(z, kind, f, i, m):
    """the same from the formulas"""
    g = dict(f, sfirst=f.get("sfirst", 0) & 255, nfirst=f.get("nfirst", 0) & 0xFFFF)
    d, h, c, p = (int(a[i]) for a in S.grid(z))
    if kind == "tile_mat":
        a = S.mat(z, g)
        k = np.flatnonzero(a["tile"] == i)
        if not len(k): return np.zeros(0, S.I), np.zeros(0, S.I)
        x = S.mat_in(z, g, a, k)
        w = (g["base"] // BLOCK + int(a["mi"][k[0]]) * g["bstep"]) * BLOCK
        read = [S.whole(d, h, np.arange(w, w + g["outs"] * (g["beats1"] + 1)))] + ([] if g["keep"] else [np.asarray(x[0] if isinstance(x, tuple) else x).ravel()])
        return np.unique(np.concatenate(read)), S.mat_out(z, g, a, k)[0]
    live = {x: set(range(len(r))) for x, r in m.table.items()}
    a = S.att(z, g, live)
    k = np.flatnonzero(a["tile"] == i)
    a = {n: (x[k] if isinstance(x, np.ndarray) and len(x) == len(a["tile"]) else x) for n, x in a.items()} if len(k) else None
    if a is None: return np.zeros(0, S.I), np.zeros(0, S.I)
    read = [S.att_in(z, g, a).ravel()]
    for ch in np.unique(a["chain"]):
        x = np.flatnonzero(a["chain"] == ch)[0]
        r, v, tau = m.table[d, h][int(a["rho"][x])], int(S.home(z, a["T"][x])[2]), int(a["tau"][x])
        at = g["list"] + v * g["listep"] + 4 * int(a["g"][x]) * g["lgstep"]
        n = -(-g["top"] * 8 // 64)
        read.append(S.whole(d, h, np.arange(at, at + n)))
        for u in (Blank.show(at, n).view("<u8")[:g["top"]] & (1 << 21) - 1).tolist():
            if u << g["unit"] <= r.len + tau:
                e = S.entries(g, dict(base=r.base, cap=r.cap), int(a["g"][x]), np.arange(u << g["unit"], u + 1 << g["unit"]))
                read.append(S.whole(d, h, (np.asarray(e)[:, None] + np.arange(g["kesize"])).ravel()))
    return np.unique(np.concatenate(read)), S.att_out(z, g, a)[0]


def compare(ref, z, Z, kind, f, tiles, name):
    """-> (tiles compared, text of the first difference or None)"""
    grid = tuple(S.grid(Z))
    n = 0
    for i in tiles:
        d, h, c, p = (int(a[i]) for a in grid)
        x, y = next((x, y) for hh, cc, pp, x, y in z.tile_nodes(d) if (hh, cc, pp) == (h, c, p))
        r, w, m = play(ref, z, kind, f, NS(kind="tile", d=d, x=x, y=y, id=(d, x, y), bank={f["bank"]: np.zeros((Z.rows, (f.get("beats1", 0) + 1) * 64), np.uint8)}))
        r0, w0 = expect(Z, kind, f, i, m)
        n += len(w0) > 0
        if len(w) != len(np.unique(w)): return n, f"{name}: tile {(d, h, c, p)} writes a unit twice"
        for what, a, b in (("writes", np.sort(w), np.sort(w0)), ("reads", r, r0)):
            if len(a) != len(b) or (a != b).any():
                more, less = np.setdiff1d(a, b), np.setdiff1d(b, a)
                show = lambda q: f"(die {q[0] >> 32}, half {q[0] >> 31 & 1}, unit {q[0] & 0x7FFFFFFF})" if len(q) else "-"
                return n, f"{name}: tile {(d, h, c, p)} {what} {len(a)} units, the text asks for {len(b)}; too many {len(more)} {show(more)}, missing {len(less)} {show(less)}"
    return n, None


def full(rules, kind, f):
    g = {k: 0 for k in rules.REC[kind]}
    g.update(f)
    return g


def at_random(ref, rules, n, bad):
    r = np.random.default_rng(3)
    pick = lambda *a: int(r.choice(a))
    for name, Z in (("chip", S.CHIP), ("demo", S.DEMO)):
        z, got = rules.die(name), 0
        for k in range(n):
            gx, gy, own, e4 = pick(*range(Z.cols.bit_length())), pick(*range(Z.tall.bit_length())), pick(0, 1) if Z.die else 0, pick(0, 1)
            beats, u, both = pick(1, 2, 4, 8, 20), pick(1, 2, 4, 8), pick(0, 1) if Z.die else 0
            first = int(r.integers(-3, 3))
            f = dict(gx=gx, gy=gy, own=own, sfirst=first, slast=min((Z.sets >> own) - 1, max(first, 0) + pick(0, 1, 3)), e4=e4, both=both, bank=pick(0, 1), keep=pick(0, 0, 0, 1), beats1=beats - 1, outs=u * 64 // (2 - e4), base=64 * 5000,
                     bstep=-(-u * 64 // (2 - e4) * beats // 64), xbase=64 * 200000, xstep=4 * beats * 128 if beats > 2 else beats, xshare=pick(0, 4 * -(-beats // 4)) if beats > 2 else 0, dest=64 * 900000, tstep=u * 256 if u > 2 else 4 * u, lstep=u * 4 if u <= 2 else u,
                     rexp=0, tag=3)
            if u <= 2: f.update(tstep=u, lstep=1024 * u)
            a = compare(ref, z, Z, "tile_mat", full(rules, "tile_mat", f), r.choice(2 * Z.halves * Z.tiles if Z.die else Z.tiles, 6 if Z.die else 4, replace=False), f"{name}, matrix {f}")
            got += a[0]
            if a[1]: bad.append(a[1])
            f = dict(gx=pick(0, 1), gy=0, both=both, e4=e4, srca=1, chosen=1, causal=1, hg1=pick(1, 3) if Z is S.DEMO else 31, q1=pick(1, 3), beats1=3, kesize=4, voff=1, outs=192, unit=4, nfirst=int(r.integers(-9, 40)) if Z.die else pick(0, -2, 3), qbase=64 * 40000, qstep=256,
                     list=64 * 70000, listep=64, top=pick(5, 40), koff=pick(0, 4), kstep=0, dest=64 * 90000, tstep=1024, lstep=0, rexp=0, bank=pick(0, 1), c=1, k=1)
            f["tg1"] = f["q1"]
            if 1 << f["gx"] < f["tg1"] + 1: f["gx"] = min(Z.cols, f["tg1"] + 1).bit_length() - 1 if Z.cols >= f["tg1"] + 1 else f["gx"]
            if 1 << f["gx"] < f["tg1"] + 1: f["gy"] = Z.tall.bit_length() - 1
            if 1 << f["gx"] + f["gy"] < f["tg1"] + 1: continue
            a = compare(ref, z, Z, "tile_att", full(rules, "tile_att", f), r.choice(2 * Z.halves * Z.tiles if Z.die else Z.tiles, 8 if Z.die else 4, replace=False), f"{name}, attention {f}")
            got += a[0]
            if a[1]: bad.append(a[1])
        print(f"{name}: records at random, {got} tiles at work compared, {len(bad)} records differ so far", flush=True)


def tables(ref, rules, names, bad):
    import mkchip
    import mktable
    r = np.random.default_rng(9)
    context, layers, some = int(os.environ.get("CONTEXT", 94144)), int(os.environ.get("LAYERS", 3)), int(os.environ.get("TILES", 12))
    for name in names:
        small = name.startswith("demo")
        for w in map(int, os.environ.get("WAVES", "1,2").split(",")):
            t = mktable.make(name, "demo", w, 2) if small else mkchip.make(name, context, w, layers)
            Z = S.DEMO if small else S.CHIP
            seen, got, skip, both, first = {}, 0, {}, 0, None
            for i, e in enumerate(t.entries):
                if not e["kind"].startswith("tile"): continue
                f = full(rules, e["kind"], e["f"])
                key = (e["kind"], *(f[k] for k in f if k not in ("tag", "bank", "dest", "xbase", "qbase", "list", "base", "wait_cnt", "wait_val", "add_cnt", "add_val")))
                if key in seen: continue
                seen[key] = i
                if e["kind"] not in ("tile_mat", "tile_att"): skip[e["kind"]] = skip.get(e["kind"], 0) + 1; continue
                n = len(tuple(S.grid(Z))[0])
                try: a = compare(ref, t.die, Z, e["kind"], f, r.choice(n, min(n, some), replace=False), f"{name}, {w} waves, record {i} ({e['kind']}, layer {e['layer']})")
                except AssertionError as x: skip[f"refused by the reference: {str(x)[:60]}"] = skip.get(f"refused by the reference: {str(x)[:60]}", 0) + 1; continue
                got += a[0]
                both += f["both"]
                if a[1]: bad.append(a[1])
            print(f"{name}, {w} waves: {len(seen)} different tile records, {got} tiles at work compared, {both} records store in both dies; not played: {skip or 'none'}; {len(bad)} records differ so far", flush=True)


def main(names):
    import rules
    import soc_ref as ref
    ref.E4 = Flat((256,))
    ref.ATT.attend = lambda Q, *a: (np.zeros((len(Q), 192), np.int64), None)
    bad = []
    at_random(ref, rules, int(os.environ.get("COUNT", 60)), bad)
    tables(ref, rules, names or ["demo_a", "demo_b", "deepseek-v4.1-flash", "minimax-m4"], bad)
    for x in bad[:12]: print("   DIFFERS", x)
    print(f"{'FAIL' if bad else 'PASS'}: {len(bad)} records differ")
    return bool(bad)


if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))
