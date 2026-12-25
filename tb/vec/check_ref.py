#!/usr/bin/env python3
"""The definitions behind ref.py, checked with exact fractions.

  python tb/vec/check_ref.py         writes results/vec_ref.json, ends with an error if anything differs

The benches show that RTL and ref.py agree; this shows that both do what they claim: nearest number, ties to
even, limits, scales, order. Everything here is calculated from the definition of a format, by trying all
candidates where possible, without the functions of ref.py. How good the approximations (SiLU, sigmoid,
1/sqrt, sine) are is measured in accuracy.py.
"""
import json
import os
import sys
from fractions import Fraction as F
from pathlib import Path

import numpy as np
import ref

OUT = Path(os.environ.get("RESULTS", Path(__file__).resolve().parents[2] / "results"))
r = np.random.default_rng(20261225)
two = lambda e: F(2) ** int(e)
count = {}


def check(name, got, want):
    n = count.setdefault(name, dict(compared=0, wrong=0))
    n["compared"] += 1
    if got != want:
        n["wrong"] += 1
        if n["wrong"] < 4:
            print(f"{name}: {got} instead of {want}")


def exponent(v):
    """floor(log2(v))"""
    e = v.numerator.bit_length() - v.denominator.bit_length()
    return e if two(e) <= v else e - 1


def rounded(v, digits, low, largest=None, subnormal=True):
    """v to a float with so many digits after the leading one: nearest, ties to even; low = smallest exponent."""
    if v == 0:
        return v
    unit = two(max(exponent(abs(v)), low) - digits)
    n, rest = divmod(abs(v) / unit, 1)
    x = (n + (rest > F(1, 2) or (rest == F(1, 2) and n % 2 == 1))) * unit
    if not subnormal and x < two(low):
        x = F(0)
    if largest is not None:
        x = min(x, largest)
    return x if v > 0 else -x


def short_float(code, mw):
    s, e, f = code >> mw + 7, code >> mw - 1 & 255, code & (1 << mw - 1) - 1
    return F(0) if e == 0 else (-1) ** s * (1 + F(f, 1 << mw - 1)) * two(e - 127)


def fp16_of_sorting_code(c):
    m = c - 0x8000 if c >= 0x8000 else 0x7FFF - c
    v = F(m & 1023, 1 << 24) if m >> 10 == 0 else (1 + F(m & 1023, 1024)) * two((m >> 10) - 15)
    return v if c >= 0x8000 else -v


def sums():
    """Whole numbers of all sizes, both ends of the range, and numbers halfway between two results."""
    v = [0, 1, -1, 2**57 - 1, -2**57] + [int(a) >> int(k) for a, k in zip(r.integers(-2**57, 2**57, 4000), r.integers(0, 57, 4000))]
    for digits, room in ((8, 48), (11, 45), (12, 44)):
        half = [(2 * int(a) + 1) << int(k) for a, k in zip(r.integers(1 << digits - 1, 1 << digits, 500), r.integers(0, room, 500))]
        v += half + [-h for h in half]
    return v


def main():
    whole = sums()
    v = np.array(whole, np.int64)
    for mw, frac, exp in ((8, 20, 0), (12, 18, 0), (8, 20, -32), (12, 18, 31)):
        for a, c in zip(whole, ref.from_fixed(v, frac, mw, exp)):
            check(f"sum to a float of {mw} bits", short_float(int(c), mw), rounded(a * two(exp - frac), mw - 1, -126, subnormal=False))
    for exp in (0, -20, -32, 17, 31):
        code = ref.score16(v, 20, exp)
        for a, c in zip(whole, code):
            check("sum to an FP16 score", fp16_of_sorting_code(int(c)), rounded(a * two(exp - 20), 10, -14, F(65504)))
        check("scores sort like the sums", bool((np.diff(code[np.argsort(v, kind="stable")]) >= 0).all()), True)

    for c in range(127):
        check("values of E4M3", F(int(ref.E4M3[c]), 512), F(c & 7, 8) * two(-6) if c < 8 else (1 + F(c & 7, 8)) * two((c >> 3) - 7))
    t = np.concatenate([r.integers(1, 1 << 25, 6000) >> r.integers(0, 25, 6000), np.tile((2 * np.arange(8, 16) + 1) << 3, 20)])
    x = np.concatenate([r.integers(-40, 0, 6000), np.repeat(np.arange(-20, 0), 8)])
    s = r.integers(0, 2, t.size)
    for a, b, c, code in zip(t, x, s, ref.to_e4m3(s, t, x)):
        check("rounding to E4M3", (-1) ** (int(code) >> 7) * F(int(ref.E4M3[code & 127]), 512), (-1) ** int(c) * rounded(int(a) * two(b), 3, -6, F(448)))

    size = [F(0), F(1, 2), F(1), F(3, 2), F(2), F(3), F(4), F(6)]
    scales = [F(int(c), 512) for c in ref.E4M3]
    for k in range(1500):
        e, z = np.clip(int(r.integers(-14, 14)) - r.integers(0, 8, 16), -30, 20), int(r.integers(0, 14))
        m, s = r.integers(1 << 15, 1 << 16, 16) >> z << z, r.integers(0, 2, 16)
        m[r.random(16) < (0.1 if k else 1)] = 0             # the first block is empty
        p = [int(a) * two(b - 15) for a, b in zip(m, e)]
        scale, codes = ref.fp4_block(s, e, m)
        far = [abs(max(p) / 6 - q) for q in scales[1:]]     # the scale is never zero
        check("scale of an FP4 block", int(scale), max(i + 1 for i, q in enumerate(far) if q == min(far)))
        for a, b, c in zip(p, s, codes):
            far = [abs(a - scales[int(scale)] * q) for q in size]
            best = [i for i, q in enumerate(far) if q == min(far)]
            i = best[0] if len(best) == 1 else next(i for i in best if i % 2 == 0)
            check("codes of an FP4 block", int(c), i | (int(b) << 3 if i else 0))

    for a, b, k in zip(r.integers(1, 1 << 24, 3000), r.integers(1, 1 << 40, 3000), r.integers(0, 110, 3000)):
        q = F(int(a), int(b) << int(k))
        check("quotient to BF16", short_float(ref.bf16_ratio(int(a), int(b) << int(k)), 8), rounded(q, 7, -126) if q >= two(-126) else F(0))
    for d_eps in 10.0 ** np.linspace(-18, 12, 4000):
        e, m = ref.deps_code(d_eps)
        check("code of d*eps within 0.8 %", 0 <= e < 256 and m < 256 and abs(m * two(16 + 2 * (e - 138)) / F(d_eps) - 1) <= F(8, 1000), True)

    wrong = sum(n["wrong"] for n in count.values())
    OUT.mkdir(exist_ok=True)
    (OUT / "vec_ref.json").write_text(json.dumps(dict(command="python tb/vec/check_ref.py", compared=sum(n["compared"] for n in count.values()), wrong=wrong, parts=count), indent=1) + "\n")
    print(json.dumps(count, indent=1))
    sys.exit(bool(wrong))


main()
