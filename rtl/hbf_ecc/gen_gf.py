#!/usr/bin/env python3
"""Constant tables of the base-die BCH code, written into bch_code_pkg.sv.

  python rtl/hbf_ecc/gen_gf.py           rewrite the generated part of the package
  python rtl/hbf_ecc/gen_gf.py --check   exit 1 if the package is not up to date

The code is fixed for the project: GF(2^10) with x^10 + x^3 + 1, roots a^1, a^3, ..., a^11
(t = 6), 512 data bits, shortened from 1023 to 572; bch_code_pkg.sv gives the bit order.
Every table below follows from these numbers. The simulators would have to evaluate the
same thing as constant functions, which Verilator cannot do in reasonable memory.
"""
import sys
from pathlib import Path

M, PRIM, T, K = 10, 0b100_0000_1001, 6, 512
Q = (1 << M) - 1
PKG = Path(__file__).resolve().parent / "bch_code_pkg.sv"
BEGIN = "    // ---- tables written by gen_gf.py; do not edit by hand ----\n"
END = "    // ---- end of the tables written by gen_gf.py ----\n"

# a^e as an integer whose bit b is the coefficient of a^b
EXP = [1]
for _ in range(Q - 1):
    a = EXP[-1] << 1
    EXP.append(a ^ PRIM if a >> M else a)
assert len(set(EXP)) == Q, "x^10 + x^3 + 1 must be primitive"


def gmul(a, b):
    """Product in GF(2^10) by shift and add."""
    p = 0
    for i in range(M):
        if b >> i & 1:
            p ^= a << i
    for k in range(2 * M - 2, M - 1, -1):
        if p >> k & 1:
            p ^= PRIM << (k - M)
    return p


def clmul(a, b):
    """Product of two polynomials over GF(2), bit i = coefficient of x^i."""
    p = 0
    while b:
        if b & 1:
            p ^= a
        a, b = a << 1, b >> 1
    return p


def coset(j):
    out, e = [], j
    while e not in out:
        out.append(e)
        e = 2 * e % Q
    return out


def minimal_poly(j):
    """prod over the conjugates of a^j of (x + a^e); the coefficients must come out 0 or 1."""
    c = [1]                                     # coefficients in GF(2^10), c[i] of x^i
    for e in coset(j):
        nxt = [0] * (len(c) + 1)
        for i, ci in enumerate(c):
            nxt[i + 1] ^= ci
            nxt[i] ^= gmul(ci, EXP[e])
        c = nxt
    assert all(ci in (0, 1) for ci in c)
    return sum(ci << i for i, ci in enumerate(c))


MIN = {j: minimal_poly(j) for j in range(1, 2 * T, 2)}
GEN = 1
for j in sorted(MIN):
    GEN = clmul(GEN, MIN[j])
R = GEN.bit_length() - 1
N = K + R
assert R == 60 and len({MIN[j] for j in MIN}) == T, "six different minimal polynomials of degree 10"


def pmod(a, g):
    """a mod g over GF(2)."""
    dg = g.bit_length() - 1
    while a.bit_length() - 1 >= dg:
        a ^= g << (a.bit_length() - 1 - dg)
    return a


REM = [pmod(1 << (R + i), GEN) for i in range(K)]           # check bits of data bit i
ENC_MASK = [sum((REM[i] >> j & 1) << i for i in range(K)) for j in range(R)]
PAR_MASK = sum((1 ^ bin(REM[i]).count("1") & 1) << i for i in range(K))
SYN_MASK = [sum((EXP[j * k % Q] >> b & 1) << k for k in range(N)) for j in range(1, 2 * T, 2) for b in range(M)]
SQ = [EXP[2 * i % Q] for i in range(M)]
# MULMAT[e], bit b*M + c: bit b of a^(e+c). Bits b*M+M-1 .. b*M select the bits of x
# whose XOR is bit b of x * a^e.
MULMAT = [sum((EXP[(e + c) % Q] >> b & 1) << (b * M + c) for b in range(M) for c in range(M)) for e in range(Q)]


def hexv(width, v):
    return f"{width}'h{v:0{(width + 3) // 4}x}"


def table(decl, width, vals, per_line=1):
    rows = [", ".join(hexv(width, v) for v in vals[i:i + per_line]) for i in range(0, len(vals), per_line)]
    return f"    {decl} = '{{\n        " + ",\n        ".join(rows) + "};\n"


def section():
    s = BEGIN
    s += f"    localparam int R  = {R};".ljust(48) + "// degree of g(x)\n"
    s += "    localparam int N  = K + R;                  // 572 cells under the BCH code\n"
    s += "    localparam int CW = N + 4;                  // 576 cells per word\n"
    s += "    localparam int MK = N + 1;                  // first of the marker cells c[575:573]\n"
    s += "    localparam int NM = CW - MK;                // 3 marker cells\n"
    s += "    // minimal polynomials of a^1, a^3, .., a^11 and their product g(x); bit i = coefficient of x^i\n"
    for j in sorted(MIN):
        s += f"    //   m{j:<2d} = {hexv(M + 1, MIN[j])}\n"
    s += f"    localparam logic [R:0] GEN = {hexv(R + 1, GEN)};\n"
    s += "    // ENC_MASK[j]: data bits that check bit j depends on (x^(R+i) mod g(x), bit j)\n"
    s += table("localparam logic [K-1:0] ENC_MASK [R]", K, ENC_MASK)
    s += "    // data bits that the parity cell depends on: bit i flips it, and once more per check bit it flips\n"
    s += f"    localparam logic [K-1:0] PAR_MASK = {hexv(K, PAR_MASK)};\n"
    s += "    // SYN_MASK[M*i + b]: cells in polynomial order (bit k = x^k) that bit b of S_(2i+1) depends on\n"
    s += table("localparam logic [N-1:0] SYN_MASK [T*M]", N, SYN_MASK)
    s += "    // ALPHA[e] = a^e\n"
    s += table("localparam gf_t ALPHA [Q]", M, EXP, 16)
    s += "    // SQ[i] = a^(2i): bit i of x contributes it to x^2\n"
    s += table("localparam gf_t SQ [M]", M, SQ, 10)
    s += "    // MULMAT[e][b*M +: M]: bits of x whose XOR is bit b of x * a^e\n"
    s += table("localparam logic [M*M-1:0] MULMAT [Q]", M * M, MULMAT, 4)
    return s + END


def main():
    text = PKG.read_text()
    head, rest = text.split(BEGIN)
    _, tail = rest.split(END)
    new = head + section() + tail
    if "--check" in sys.argv:
        sys.exit(0 if new == text else 1)
    PKG.write_text(new)
    print(f"{PKG.name}: g(x) of degree {R}, {len(ENC_MASK)} check bits, {len(SYN_MASK)} syndrome bits")


if __name__ == "__main__":
    main()
