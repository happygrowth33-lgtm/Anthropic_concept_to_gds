"""The share formulas and address rules of tools/soc/rules.py against mine (shares.py), tile by tile and row by row.

  python tb/soc/ref/test_shares.py [n [seed]]      places of many blocks, all tokens, then n shapes at random (default 100) on both dies"""
import os
import sys
from pathlib import Path

import numpy as np

import shares
from shares import CHIP, DEMO, I

sys.path.insert(0, os.environ.get("TOOLS", str(Path(__file__).resolve().parents[3] / "tools/soc")))
import rules  # noqa: E402


def places(z, d, r):
    b = r.integers(0, 1 << 25, 200000)
    assert (d.port(b) == shares.port(z, b)).all() and (d.place(b) == shares.place(z, b)).all(), "port or place of a block"
    assert (d.block(shares.port(z, b), shares.place(z, b)) == b).all(), "back from port and place"
    T = np.arange(z.sets << z.lg)
    for his, mine in zip(d.cut(T), shares.home(z, T)): assert (his == mine).all(), "home of a token"
    for die in range(z.dies):
        for h in range(z.halves):
            u = np.arange(len(T) // z.dies // z.halves)                 # slots
            t = shares.token(z, die, h, u)
            v = shares.home(z, t)[2]
            assert (d.line(die, u) == v).all() and (d.token(h, v) == t).all() and (d.slot(v) == u).all(), "line and token of a slot"
    assert d.lines == len(T) // z.halves
    return len(b), len(T)


def matrix(z, d, f):
    """-> rows compared"""
    g = dict(f, sfirst=f["sfirst"] & 255)
    m = shares.mat(z, g)
    n = 0
    for i, (die, h, c, p) in enumerate(zip(*shares.grid(z))):
        a = d.mat_share(f, die, h, c, p)
        k = np.flatnonzero(m["tile"] == i)
        assert (a is None) == (len(k) == 0), ("one of us thinks that a tile is idle", f, i)
        if a is None: continue
        assert (m["mi"][k] == a[0]).all() and (m["fs"][k] == a[1]).all() and (m["T"][k] == a[2]).all() and (m["row"][k] == np.arange(z.rows)).all(), ("share", f, i)
        n += len(k)
    assert rules.rects_at_work(d, f) == m["working"], ("rectangles at work", f)
    return n


def attention(z, d, f, live):
    g = dict(f, nfirst=f["nfirst"] & 0xFFFF)
    a = shares.att(z, g, live)
    n = 0
    for i, (die, h, c, p) in enumerate(zip(*shares.grid(z))):
        rows = {}
        for ch in d.att_share(f, die, c, p, lambda rho: rho in live[die, h]):
            for r in np.flatnonzero(ch["head"] >= 0):
                rows[ch["chain"] * len(ch["head"]) + int(r)] = (ch["rho"], int(ch["tau"][r]), int(ch["head"][r]), ch["part"], ch["g"], int(d.token(h, ch["line"][r])))
        k = np.flatnonzero(a["tile"] == i)
        mine = {int(a["row"][x]): tuple(int(a[y][x]) for y in ("rho", "tau", "j", "part", "g", "T")) for x in k}
        assert mine == rows, ("attention", f, i, {r: (mine.get(r), rows.get(r)) for r in set(mine) | set(rows) if mine.get(r) != rows.get(r)})
        n += len(mine)
    return n


def main(n=100, seed=1):
    r = np.random.default_rng(seed)
    pick = lambda *a: int(r.choice(a))
    for name, z in (("chip", CHIP), ("demo", DEMO)):
        d = rules.die(name)
        assert (d.low, d.half, d.vt, d.die, d.sets, d.cols, d.rows_y, d.port_lg, d.nch) == (z.low, z.half, z.vt, z.die, z.sets, z.cols, z.tall, z.plg, z.nch)
        b, t = places(z, d, r)
        got = [0, 0]
        for _ in range(n):
            gx, gy = pick(*range(z.cols.bit_length())), pick(*range(z.tall.bit_length()))
            first = int(r.integers(-6, z.sets))
            own = pick(0, 1) if z.die else 0
            f = dict(gx=gx, gy=gy, own=own, sfirst=first, slast=min(max(first, 0) + int(r.integers(0, z.sets)), (z.sets >> own) - 1))
            got[0] += matrix(z, d, f)
        tries = 0
        while tries < n:
            C, glg, P = pick(0, 1), pick(0, 0, 1, 2, 3), pick(1, 1, 2, 3, 4)
            long = z.rows >> C
            Hg = pick(*[h for h in (1, 2, 4, 8, 16, 32, 64, 128) if h <= long])
            chosen, q = pick(0, 1), int(r.integers(1, 17 if z is CHIP else 5))
            Tc = 1 if chosen else long // Hg
            Tg = -(-q // Tc)
            gx, gy = pick(*range(z.cols.bit_length())), pick(*range(z.tall.bit_length()))
            if (1 << gx + gy + C) < Tg: continue                        # a list needs more chains than a rectangle has
            tries += 1
            most = min(d.requests, (z.sets << z.vt + z.low) // q)
            live = {(a, b): set(int(x) for x in np.flatnonzero(r.random(most) < .8)) for a in range(z.dies) for b in range(z.halves)}
            f = dict(gx=gx, gy=gy, chains=C, glg=glg, hg1=Hg - 1, q1=q - 1, p1=P - 1, tg1=Tg - 1, chosen=chosen, nfirst=int(r.integers(-20, most * P << glg)))
            got[1] += attention(z, d, f, live)
        print(f"{name}: {b} blocks and {t} tokens the same; {n} matrix shapes with {got[0]} rows and {tries} attention shapes with {got[1]} rows give the same shares")


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
