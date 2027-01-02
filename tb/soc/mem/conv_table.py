#!/usr/bin/env python3
"""The conversion of soc.md 6.3 with fractions, number by number, against the table that the bench uses (ref.h) and against the reference of the vector unit (tb/vec/ref.py).

  python tb/soc/mem/run.py conv
Definitions: code = E2M1 {sign, 0 .5 1 1.5 2 3 4 6}; conv 1: scale = E4M3, its sign has no meaning, 0x7F counts as 480; conv 2: scale = 2^(s - 127).
Result: the nearest E4M3 number, ties to the even code, at most 448 (0x7E), +0 for everything that is zero or rounds to zero."""
import subprocess
import sys
from fractions import Fraction as Q
from pathlib import Path

HERE = Path(__file__).resolve().parent
FP4 = [Q(0), Q(1, 2), Q(1), Q(3, 2), Q(2), Q(3), Q(4), Q(6)]


def e4m3(c):
    e, m = c >> 3 & 15, c & 7
    return Q(m, 8) / 64 if e == 0 else Q(8 + m, 8) * Q(2) ** (e - 7)


VALUES = [e4m3(c) for c in range(127)]                                  # 0x7F is NaN and never a result


def nearest(v):
    if v >= VALUES[-1]: return 126
    hi = next(c for c in range(127) if VALUES[c] > v)
    lo = hi - 1
    a, b = v - VALUES[lo], VALUES[hi] - v
    return lo if a < b or (a == b and lo % 2 == 0) else hi


def exact(conv, s, k):
    scale = (e4m3(s & 127) if conv == 1 else Q(2) ** (s - 127))
    c = nearest(FP4[k & 7] * scale)
    return c | (k & 8) << 4 if c else 0


def third():
    """the same from the reference of the vector unit, which another author has written"""
    sys.path.insert(0, str(HERE.parents[1] / "vec"))
    try:
        import numpy as np
        import ref
    except Exception as e:
        return None, str(e)
    out = {}
    twice = [0, 1, 2, 3, 4, 6, 8, 12]
    for conv in (1, 2):
        for s in range(256):
            m, x = ((s & 127) if (s & 127) < 8 else 8 + (s & 7), (max((s & 127) >> 3, 1)) - 10) if conv == 1 else (1, s - 127)
            t = np.array([twice[k & 7] * m for k in range(16)], np.int64)
            got = ref.to_e4m3(np.array([k >> 3 for k in range(16)], np.int64), t, np.where(t == 0, 0, x - 1))     # it wants a zero with a small exponent, as its callers give it
            out[conv, s] = [int(c) for c in got]
    return out, ""


def main(d, rtl):
    import run
    prog = run.build_stand(d, rtl)
    text = subprocess.run([str(prog), "mode=table"], capture_output=True, text=True, check=True).stdout.split()
    table = {(int(t[0]), int(t[2:4], 16)): bytes.fromhex(t[5:]) for t in text}
    bad = n = 0
    other, why = third()
    for conv in (1, 2):
        for s in range(256):
            for k in range(16):
                want = exact(conv, s, k)
                n += 1
                if table[conv, s][k] != want: bad += 1; print(f"conv {conv} scale {s:02X} code {k:X}: ref.h {table[conv, s][k]:02X}, exact {want:02X}")
                if other and other[conv, s][k] != want: bad += 1; print(f"conv {conv} scale {s:02X} code {k:X}: tb/vec/ref.py {other[conv, s][k]:02X}, exact {want:02X}")
    print(f"{n} conversions, {bad} differ" + ("" if other else f"; tb/vec/ref.py not compared: {why}"))
    return bad != 0
