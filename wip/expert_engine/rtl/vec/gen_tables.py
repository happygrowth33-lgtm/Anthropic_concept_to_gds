#!/usr/bin/env python3
"""Tables of the function units: sigmoid, reciprocal square root, sine.

  python rtl/vec/gen_tables.py           writes vec_tables.sv next to this script
  python rtl/vec/gen_tables.py --check   compares the file with a fresh calculation

A table holds straight lines. With an offset o of OB bits inside a segment the units compute
    y = (base * 2**OB + 2**(OB-1) - slope * o) >> OB        (sine: + slope * o)
so base and slope are integers in units of the last place of y. The argument of a table is cut,
not rounded, and the table holds the values of the middle of each step. For every segment the pair
with the smallest largest error over all offsets is taken. All arithmetic is decimal with 40
digits: the tables do not depend on the machine.
"""
import sys
from decimal import Decimal as D, ROUND_HALF_EVEN, getcontext
from functools import lru_cache
from pathlib import Path

getcontext().prec = 40
LN2 = D(2).ln()
PI = D("3.141592653589793238462643383279502884197")

LOG2E_F = 17                                    # fraction bits of the constant log2(e)
LOG2E = int((D(1) / LN2 * 2**LOG2E_F).to_integral_value(ROUND_HALF_EVEN))

SIG_ROWS, SIG_IB, SIG_OB, SIG_F = 12, 3, 8, 13  # rows, index bits, offset bits, fraction bits of the result
RSQ_IB, RSQ_OB, RSQ_F = 5, 10, 14               # per octave: 2**5 segments
SIN_IB, SIN_OB, SIN_F = 6, 8, 12                # a quarter turn in 2**6 segments


def fit(points, ob, top):
    """points: exact values at o = 0 .. 2**ob-1 in units of the last place; no y may be above top.

    Returns (base, slope), slope positive for a falling line.
    """
    n = 1 << ob
    rnd = lambda v: int(v.to_integral_value(ROUND_HALF_EVEN))
    s0 = rnd((points[0] - points[-1]) / (n - 1) * n)
    best = None
    for s in (s0 - 1, s0, s0 + 1):
        r = [p + D(s * o) / n for o, p in enumerate(points)]
        b0 = rnd((max(r) + min(r)) / 2)
        for b in (b0 - 1, b0, b0 + 1):
            y = [(b * n + n // 2 - s * o) >> ob for o in range(n)]
            err = max(abs(v - p) for v, p in zip(y, points))
            if 0 <= min(y[0], y[-1]) and max(y[0], y[-1]) <= top and (best is None or err < best[0]):
                best = (err, b, s)
    return best[1:]


@lru_cache(None)
def sigmoid_table():
    """[row][segment]: sigmoid(-a) * 2**row with a = (row + f) * ln 2, f the fraction.

    Rows SIG_ROWS-1 and up share one row: there 1 + exp(-a) is 1 to within half a unit of BF16.
    """
    out = []
    for row in range(SIG_ROWS):
        line = []
        for j in range(1 << SIG_IB):
            f = [(D(j) + (D(o) + D("0.5")) / (1 << SIG_OB)) / (1 << SIG_IB) for o in range(1 << SIG_OB)]
            r = [(-x * LN2).exp() for x in f]
            if row < SIG_ROWS - 1:
                r = [x / (1 + x / (1 << row)) for x in r]
            line.append(fit([x * 2**SIG_F for x in r], SIG_OB, 2**SIG_F - 1))
        out.append(line)
    return out


@lru_cache(None)
def rsqrt_table():
    """[octave][segment]: 1/sqrt(a) for a in [1, 2) and [2, 4)."""
    out = []
    for octave in (1, 2):
        line = []
        for j in range(1 << RSQ_IB):
            a = [octave * (1 + (D(j) + (D(o) + D("0.5")) / (1 << RSQ_OB)) / (1 << RSQ_IB)) for o in range(1 << RSQ_OB)]
            line.append(fit([2**RSQ_F / x.sqrt() for x in a], RSQ_OB, 2**RSQ_F - 1))
        out.append(line)
    return out


def sine(x):
    s = t = x
    k = 1
    while abs(t) > D(10)**-35:
        t *= -x * x / ((k + 1) * (k + 2))
        k += 2
        s += t
    return s


@lru_cache(None)
def sine_table():
    """[segment]: sin(z * pi/2), z in [0, 1); (base, rise per segment).

    With the values of the middle of each step, reading the table at ~z gives exactly the cosine.
    """
    out = []
    for j in range(1 << SIN_IB):
        z = [(D(j) + (D(o) + D("0.5")) / (1 << SIN_OB)) / (1 << SIN_IB) for o in range(1 << SIN_OB)]
        b, s = fit([sine(x * PI / 2) * 2**SIN_F for x in z], SIN_OB, 2**SIN_F)
        out.append((b, -s))
    return out


def module(name, note, ib, bw, sw, entries):
    """entries: list of (base, slope) of length 2**ib."""
    assert len(entries) == 1 << ib
    assert all(0 <= b < 1 << bw and 0 <= s < 1 << sw for b, s in entries)
    assert max(b for b, _ in entries).bit_length() == bw and max(s for _, s in entries).bit_length() == sw
    w = bw + sw
    body = "\n".join(f"            {ib}'d{i}: {{base, slope}} = {w}'h{b << sw | s:0{-(-w // 4)}x};" for i, (b, s) in enumerate(entries))
    return f"""
// {note}
module {name} (
    input  wire  [{ib - 1}:0] i,
    output logic [{bw - 1}:0] base,
    output logic [{sw - 1}:0] slope
);
    always_comb
        unique case (i)
{body}
        endcase
endmodule
"""


def text():
    sig = sigmoid_table()
    sig = [e for row in range(16) for e in sig[min(row, SIG_ROWS - 1)]]
    rsq = [e for octave in rsqrt_table() for e in octave]
    return ("// Written by rtl/vec/gen_tables.py. Do not edit.\n`default_nettype none"
            + module("vec_tab_sigmoid", f"sigmoid(-a) * 2**n, {SIG_F} fraction bits; index {{n, 3 bits of fraction}} of a * log2(e)", 7, 13, 10, sig)
            + module("vec_tab_rsqrt", f"1/sqrt(a), {RSQ_F} fraction bits; index {{a >= 2, 5 bits of fraction}}", 6, 14, 8, rsq)
            + module("vec_tab_sine", f"sine of a quarter turn, {SIN_F} fraction bits", 6, 12, 7, sine_table())
            + "`default_nettype wire\n")


if __name__ == "__main__":
    path = Path(__file__).resolve().parent / "vec_tables.sv"
    if "--check" in sys.argv:
        sys.exit(0 if path.read_text() == text() else "vec_tables.sv differs from its script")
    path.write_text(text())
    print(f"LOG2E = {LOG2E} (2**-{LOG2E_F}), wrote {path}")
