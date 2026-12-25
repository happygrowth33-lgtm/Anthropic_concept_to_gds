"""Exact reference of the FP8 tile, written from the arithmetic rules of the block, not from the RTL.

Everything is integer arithmetic: E4M3 numbers in units of 2**-9, products and sums in units of
2**-18. Rounding to E4M3 and BF16 is done by comparing exact numbers with the midpoints between
neighbouring representable values, so the result is right by definition.

Also here: the same attention in float64, and a softmax with the exact FP8 inputs, to measure
what the number formats cost.
"""
from bisect import bisect_left, bisect_right
from functools import lru_cache

import numpy as np

NT, NK, NV = 16, 256, 192           # tokens per block, numbers per key, numbers per value
CODES = np.array([c for c in range(256) if c & 0x7F != 0x7F], np.uint8)


# ---------------------------------------------------------------- E4M3 (OCP 8-bit floating point)
def _e4m3(c):
    s, e, m = c >> 7, c >> 3 & 15, c & 7
    v = m if e == 0 else (8 + m) << e - 1
    return -v if s else v


E4M3 = np.array([_e4m3(c) for c in range(256)], np.int64)        # value * 2**9
GRID = [_e4m3(c) for c in range(0x7F)]                           # 0 .. 448, rising with the code


def to_e4m3(v):
    """Nearest E4M3 code of float values, ties to even, saturating."""
    v = np.asarray(v, np.float64) * 512
    g = np.array(GRID, np.float64)
    a = np.abs(v)
    i = np.clip(np.searchsorted(g, a), 1, len(g) - 1)
    lo, hi = g[i - 1], g[i]
    up = (a - lo > hi - a) | ((a - lo == hi - a) & (i % 2 == 0))
    return (np.where(up, i, i - 1) | np.where(v < 0, 0x80, 0)).astype(np.uint8)


# ---------------------------------------------------------------------------------------- matmul
def matmul(w, x):
    """w: codes [outputs, inputs], x: codes [rows, inputs] -> exact sums [outputs, rows], 2**-18."""
    return E4M3[w] @ E4M3[x].T


# ------------------------------------------------------------------------------------- attention
def scale(n, c, k):
    """floor(n * c / 2**k), saturated to 22 bits; units of 2**-12."""
    return np.clip(np.asarray(n, np.int64) * c >> k, -(1 << 21), (1 << 21) - 1)


@lru_cache(None)
def _prob_steps():
    """For every pair of neighbouring E4M3 numbers a < b: the least integer q with
    2**(q / 4096 + 7) beyond their midpoint. Exact: both sides to the power of 4096."""
    steps = []
    for code in range(1, 0x79):                                  # 2**(q/4096 + 7) < 256
        mid = GRID[code - 1] + GRID[code]                        # midpoint in units of 2**-10
        lo, hi = -40 * 4096, 8 * 4096
        while lo < hi:
            q = (lo + hi) // 2
            left, right = q + (7 + 10) * 4096, mid ** 4096       # 2**left against mid**4096
            beyond = left >= 0 and ((1 << left) > right or ((1 << left) == right and code % 2 == 0))
            if beyond:
                hi = q
            else:
                lo = q + 1
        steps.append(lo)
    return steps


def prob(q):
    """E4M3 code nearest to 2**(q / 4096) * 2**7 for integer q <= 4095."""
    return np.searchsorted(np.array(_prob_steps()), np.asarray(q), side="right").astype(np.uint8)


class Head:
    """Running state of a set of query heads (rows) over the blocks of one job."""

    def __init__(self, rows):
        self.m = [None] * rows
        self.acc = np.zeros((rows, NV), np.int64)
        self.den = np.zeros(rows, np.int64)
        self.log = []

    def block(self, q, kv, length, c, k):
        """q: codes [rows, 256], kv: codes [16, 256]."""
        s = scale(E4M3[q] @ E4M3[kv].T, c, k)                    # [rows, tokens]
        val = E4M3[kv[:, NK - NV:]]                              # [tokens, 192]
        for r in range(len(self.m)):
            old, new = self.m[r], self.m[r]
            for t in range(length):
                f = int(s[r, t]) >> 12
                new = f if new is None or f > new else new
            d = 0 if old is None or new is None else new - old
            p = np.zeros(NT, np.uint8)
            if length:
                p[:length] = prob(s[r, :length] - new * 4096)
            pi = E4M3[p]
            self.acc[r] = (self.acc[r] >> min(d, 63)) + pi @ val
            self.den[r] = (self.den[r] >> min(d, 63)) + pi.sum()
            self.m[r] = new
            self.log.append((d, p))


def attend(q, blocks, lens, c, k):
    """-> BF16 codes [rows, 192], and the state."""
    h = Head(len(q))
    for kv, n in zip(blocks, lens):
        h.block(q, kv, n, c, k)
    return bf16_div(h.acc, h.den[:, None]), h


# ---------------------------------------------------------------------------------- BF16 quotient
def _div(a, d):
    """BF16 code nearest to (a * 2**-18) / (d * 2**-9), ties to even. All results are normal numbers."""
    if a == 0 or d == 0:
        return 0
    n, sign = abs(a), 0x8000 if a < 0 else 0
    e = n.bit_length() - d.bit_length()                          # 2**(e-1) < n / d < 2**(e+1)
    if (n << max(-e, 0)) < (d << max(e, 0)):
        e -= 1                                                   # now 2**e <= n / d < 2**(e+1)
    num, dn = n << max(7 - e, 0), d << max(e - 7, 0)             # n / d * 2**(7 - e) in [128, 256)
    m, r = divmod(num, dn)
    if 2 * r > dn or (2 * r == dn and m & 1):
        m += 1                                                   # 256 is the next power of two
    if m == 256:
        m, e = 128, e + 1
    return sign | (e - 9 + 127) << 7 | (m - 128)


def bf16_div(a, d):
    a, d = np.broadcast_arrays(a, d)
    return np.array([_div(int(x), int(y)) for x, y in zip(a.ravel(), d.ravel())], np.uint16).reshape(a.shape)


def bf16_float(c):
    return (np.asarray(c).astype(np.uint32) << 16).view(np.float32).astype(np.float64)


# --------------------------------------------------------------------------------------- float64
def attend_float(q, kv, scale_=1 / 16):
    """Plain softmax attention. q [rows, 256], kv [tokens, 256], real numbers."""
    s = q @ kv.T * scale_
    p = np.exp(s - s.max(1, keepdims=True))
    return p @ kv[:, NK - NV:] / p.sum(1, keepdims=True)


# --------------------------------------------------------------------------------- memory layout
def pack_block(kv):
    """[16, 256] codes -> 16 words of 256 bytes as integers."""
    return [int.from_bytes(bytes(w), "little") for w in np.asarray(kv, np.uint8).reshape(16, 256)]


def to_int(codes):
    return int.from_bytes(np.asarray(codes, np.uint8).tobytes(), "little")


if __name__ == "__main__":                                       # the constants in attn_exp.sv
    th = [bisect_left(range(4096), True, key=lambda f: (1 << f) << 4 * 4096 >= (16 + j) ** 4096) for j in range(1, 16)]
    print(th)
    assert bisect_right(_prob_steps(), 0) == 0x70 and prob(4095) == 0x78
