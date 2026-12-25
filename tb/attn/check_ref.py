#!/usr/bin/env python3
"""The reference model ref.py against a second, slow one: rational numbers and 60-digit decimals, one token and
one value at a time, straight from the definitions of the formats and the rules of the block.

  python tb/attn/check_ref.py        prints the number of comparisons and of differences
"""
import sys
from bisect import bisect_left
from decimal import Decimal, getcontext
from fractions import Fraction as F
from math import floor

import numpy as np
import ref

getcontext().prec = 60


def e4m3(c):                                        # OCP 8-bit floating point: bias 7, no infinity
    s, e, m = c >> 7, c >> 3 & 15, c & 7
    v = F(m, 8) * F(1, 64) if e == 0 else (1 + F(m, 8)) * F(2) ** (e - 7)
    return -v if s else v


def bf16(c):
    s, e, m = c >> 15, c >> 7 & 255, c & 127
    v = F(m, 128) * F(1, 2 ** 126) if e == 0 else (1 + F(m, 128)) * F(2) ** (e - 127)
    return -v if s else v


GRID = [e4m3(c) for c in range(0x7F)]               # rising


def nearest(x, grid):
    """Index of the grid point next to x >= 0, the even one of two."""
    i = min(max(bisect_left(grid, x), 1), len(grid) - 1)
    lo, hi = abs(x - type(x)(grid[i - 1])), abs(type(x)(grid[i]) - x)
    return i - 1 if lo < hi or (lo == hi and (i - 1) % 2 == 0) else i


def prob(q):                                        # 2**(q / 4096 + 7) as an E4M3 code
    return nearest(Decimal(2) ** (Decimal(q) / 4096 + 7), DGRID)


DGRID = [Decimal(g.numerator) / Decimal(g.denominator) for g in GRID]


def quotient_right(c, x):
    """Is BF16 code c the one next to the rational number x?"""
    if x == 0:
        return c == 0
    d = abs(x - bf16(c))
    return all(d < abs(x - bf16(n)) or (d == abs(x - bf16(n)) and c % 2 == 0) for n in (c - 1, c + 1))


def attend(q, blocks, lens, c, k):
    """Steps 1 to 7 for one head. -> [numerators], denominator, exact"""
    m, acc, den = None, [F(0)] * 192, F(0)
    for kv, n in zip(blocks, lens):
        s = []
        for t in range(n):
            score = sum(e4m3(int(a)) * e4m3(int(b)) for a, b in zip(q, kv[t]))
            s.append(F(min(max(floor(score * 2 ** 18 * c / F(2) ** k), -(1 << 21)), (1 << 21) - 1), 4096))
        new = max([floor(x) for x in s] + ([] if m is None else [m]), default=None)
        d = 0 if m is None else new - m
        m = new
        acc = [F(floor(a * 2 ** 18 / F(2) ** d), 2 ** 18) for a in acc]
        den = F(floor(den * 2 ** 9 / F(2) ** d), 2 ** 9)
        for t in range(n):
            p = GRID[prob(int((s[t] - m) * 4096))]
            den += p
            for i in range(192):
                acc[i] += p * e4m3(int(kv[t][64 + i]))
    return acc, den


def main():
    rng = np.random.default_rng(20261224)
    res = {}
    res["E4M3 values"] = [F(int(ref.E4M3[c]), 512) == e4m3(c) for c in map(int, ref.CODES)]
    x = np.concatenate([rng.normal(0, 1, 3000) * 2.0 ** rng.integers(-14, 10, 3000), (ref.E4M3[1:0x7E] + ref.E4M3[2:0x7F]) / 1024])
    res["rounding to E4M3, midpoints included"] = [
        int(c) & 0x7F == nearest(min(abs(F(float(v))), F(448)), GRID) and (c >> 7 == (v < 0)) for c, v in zip(ref.to_e4m3(x), x)]
    n, c, k = rng.integers(-(1 << 44), 1 << 44, 5000), rng.integers(0, 1 << 16, 5000), rng.integers(0, 64, 5000)
    res["scaled scores"] = [int(ref.scale(a, b, s)) == min(max(floor(F(int(a) * int(b), 2 ** int(s))), -(1 << 21)), (1 << 21) - 1)
                            for a, b, s in zip(n, c, k)]
    q = np.arange(-19 * 4096, 4096)
    res["probabilities, every score"] = [int(p) == prob(int(v)) for p, v in zip(ref.prob(q), q)]
    a = rng.integers(-(1 << 62), 1 << 62, 20000) >> rng.integers(16, 60, 20000)
    d = np.maximum(rng.integers(0, 1 << 28, 20000) >> rng.integers(0, 27, 20000), 1)
    res["BF16 quotients"] = [quotient_right(ref._div(int(u), int(v)), F(int(u), 512 * int(v))) for u, v in zip(a, d)]
    ok = []
    for case in range(6):
        blocks = int(rng.integers(1, 5))
        qv = ref.to_e4m3(rng.normal(0, [0.3, 1, 3][case % 3], (1, 256)))
        kv = ref.to_e4m3(rng.normal(0, 1, (blocks, 16, 256)))
        lens = rng.integers(0, 17, blocks) if case else [16] * blocks
        o, _ = ref.attend(qv, kv, lens, 47274, 25)
        acc, den = attend(qv[0], kv, [int(v) for v in lens], 47274, 25)
        ok += [quotient_right(int(v), u / den if den else F(0)) for v, u in zip(o[0], acc)]
    res["whole attention, one head, 1 to 4 blocks"] = ok
    for name, r in res.items():
        print(f"{name}: {len(r)} compared, {len(r) - sum(r)} different")
    sys.exit(not all(map(all, res.values())))


main()
