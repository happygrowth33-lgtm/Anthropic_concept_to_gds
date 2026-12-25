"""The function units of rtl/vec as arithmetic on whole numbers, bit-exact with the RTL.

Every function works on numpy integer arrays of any shape. What is rounded, where and how is
stated here in terms of values; the RTL gets there in its own way (leading-zero counts, shifts,
sticky bits). The straight-line tables come from rtl/vec/gen_tables.py.

Formats
  short float  {sign, exponent (bias 127), fraction}: value (1 + fraction) * 2**(exponent-127), exponent 0 is
               zero. mw = 8 significand bits is BF16, mw = 12 (20-bit codes) is used inside the norm unit.
  element      (sign, e, m): value (-1)**sign * m * 2**(e-15) with 2**15 <= m < 2**16, or m = 0
  E4M3         value * 2**9 = sig << max(exponent-1, 0); 0x7F and 0xFF never occur
  FP4 block    {E4M3 scale, 16 x E2M1}: value = scale * {0 .5 1 1.5 2 3 4 6}
"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "rtl/vec"))
import gen_tables as tab  # noqa: E402

I = np.int64


# ------------------------------------------------------------------ rounding and formats
def bits(v):
    """Number of bits of a non-negative integer, 0 for 0."""
    v = np.asarray(v, I)
    n = np.zeros(v.shape, I)
    for k in range(63):
        n += (v >> k) > 0
    return n


def nearest(v, drop):
    """v / 2**drop to the nearest integer, ties to even. drop may be negative."""
    v, drop = np.broadcast_arrays(np.asarray(v, I), np.asarray(drop, I))
    d = np.clip(drop, 0, 62)
    fl, rest, half = v >> d, v & ((I(1) << d) - 1), np.where(d > 0, I(1) << np.maximum(d - 1, 0), 0)
    up = (d > 0) & ((rest > half) | ((rest == half) & (fl & 1 == 1)))
    return np.where(drop >= 0, fl + up, v << np.clip(-drop, 0, 62))


def pack(sign, e, m, mw):
    """Short float from m * 2**(e-127-(mw-1)); m may be 2**mw after rounding up. e < 1 becomes zero."""
    over = m >> mw
    e, m = e + over, np.where(over == 1, m >> 1, m)
    return np.where((m == 0) | (e < 1), 0, sign << (mw + 7) | e << (mw - 1) | (m & ((1 << (mw - 1)) - 1)))


def unpack(code, mw):
    """(sign, exponent field, significand with its hidden one or 0)."""
    code = np.asarray(code, I)
    e = (code >> (mw - 1)) & 255
    return code >> (mw + 7) & 1, e, np.where(e == 0, 0, code & ((1 << (mw - 1)) - 1) | 1 << (mw - 1))


def value(code, mw=8):
    """Short float code as float64."""
    s, e, m = unpack(code, mw)
    return np.where(s == 1, -1.0, 1.0) * m * np.exp2(e - 127.0 - (mw - 1))


def from_fixed(v, frac, mw=8, exp=0):
    """Integer v, worth v * 2**(exp-frac), to a short float: nearest, ties to even."""
    v = np.asarray(v, I)
    a, sign = np.abs(v), (v < 0).astype(I)
    n = bits(a)
    return pack(sign, 127 + n - 1 - frac + exp, nearest(a, n - mw), mw)


def from_float(x, mw=8):
    """float64 to a short float: nearest, ties to even; too small becomes zero."""
    x = np.asarray(x, np.float64)
    f, e = np.frexp(np.abs(x))
    return pack((x < 0).astype(I), e.astype(I) + 126, np.rint(f * 2.0**mw).astype(I), mw)


# ------------------------------------------------------------------------ sigmoid, SiLU
def sigmoid_parts(code, mw=8):
    """(x < 0, n, q): sigmoid(-|x|) = q * 2**(-13-n)."""
    s, e, m = unpack(code, mw)
    sh = 127 + (mw - 1) + tab.LOG2E_F - 11 - e              # |x| * log2(e) in units of 2**-11, cut
    t = np.where(sh > 62, 0, (m * tab.LOG2E) >> np.clip(sh, 0, 62))
    t = np.where(e >= 127 + 7, (1 << 19) - 1, t)            # |x| >= 128
    n, seg, o = t >> 11, t >> 8 & 7, t & 255
    base, slope = np.moveaxis(np.array(tab.sigmoid_table(), I)[np.minimum(n, tab.SIG_ROWS - 1), seg], -1, 0)
    return s, n, (base * 256 + 128 - slope * o) >> 8


def silu(code):
    """BF16 to BF16."""
    s, e, m = unpack(code, 8)
    neg, n, q = sigmoid_parts(code, 8)
    w = np.where(neg == 1, q, 8192 - (q >> np.minimum(n, 62)))   # sigmoid(x) * 2**13, less 2**-n if x < 0
    p = m * w                                               # 20 fraction bits
    k = bits(p)
    ex = e - np.where(neg == 1, n, 0) + k - 21
    return np.where((p == 0) | (ex < 1), 0, pack(s, ex, nearest(p, k - 8), 8))


# ----------------------------------------------------------------------------- elements
def product(a, b, exp=0):
    """Exact product of two BF16 numbers, times 2**exp, as an element."""
    sa, ea, ma = unpack(a, 8)
    sb, eb, mb = unpack(b, 8)
    p = ma * mb
    top = p >> 15
    return sa ^ sb, ea + eb - 254 + top + exp, np.where(top == 1, p, p * 2)


def element_value(s, e, m):
    return np.where(s == 1, -1.0, 1.0) * m * np.exp2(e - 15.0)


# E4M3 numbers in units of 2**-9, code 0 .. 126
E4M3 = np.array([(c & 7) if c < 8 else (8 + (c & 7)) << ((c >> 3) - 1) for c in range(127)], I)
MAG = np.array([0, 1, 2, 3, 4, 6, 8, 12], I)                # 2 x E2M1


def fp4_block(s, e, m):
    """Elements, 16 along the last axis, to (scale code, FP4 codes)."""
    e, m = np.asarray(e, I), np.asarray(m, I)
    # magnitudes in units of 2**-27: exact from 2**-12 to 2**12, no result changes outside
    p = np.where(m == 0, 0, np.where(e > 11, I(1) << 39, np.where(e < -12, 0, m << np.clip(e + 12, 0, 23))))
    mid = 3 * (E4M3[1:-1] + E4M3[2:]) << 18                 # 6 x midpoint of neighbours, from code 1 on
    code = 1 + np.searchsorted(mid, p.max(-1), side="right")
    unit = E4M3[code][..., None] << 18
    c = np.zeros(p.shape, I)
    for k in range(1, 8):                                   # border between code k-1 and k; the even one takes a tie
        d = 4 * p - unit * (MAG[k - 1] + MAG[k])
        c += (d > 0) | ((d == 0) & (k % 2 == 0))
    return code, np.where(c == 0, 0, c | np.asarray(s, I) << 3)


def fp4_value(scale, codes):
    return E4M3[scale][..., None] / 512.0 * np.where(codes & 8, -0.5, 0.5) * MAG[codes & 7]


def fp4_word(scale, codes):
    """72-bit words {scale, 16 codes} as Python integers."""
    v = sum(np.asarray(codes)[..., k].astype(object) << (4 * k) for k in range(codes.shape[-1]))
    return v | (np.asarray(scale).astype(object) << (4 * codes.shape[-1]))


# --------------------------------------------------------------------------- swiglu_q4
def swiglu(gate, up, exp_i=0, exp_o=0, frac=20):
    """Exact sums of 16 (last axis) gates and ups to (scale, codes): SiLU(gate) * up * 2**exp_o."""
    g, u = from_fixed(gate, frac, 8, exp_i), from_fixed(up, frac, 8, exp_i)
    return fp4_block(*product(silu(g), u, exp_o))


def gate_up_rows(n):
    """Order of the weight rows of the gate+up part: row r of the result is (matrix, index), matrix 0 gate, 1 up.

    A group of 32 outputs is 4 lanes x 8; lane p holds gate rows 4p..4p+3 and then the up rows of
    the same indices, counted from the first index of the group.
    """
    r = np.arange(2 * n)
    g, p, o = r // 32, r // 8 % 4, r % 8
    return o // 4, 16 * g + 4 * p + o % 4


def join_gate_up(gate, up):
    """Interleave the rows of two matrices so that m4.pack_groups() lays them out for swiglu_q4."""
    m, i = gate_up_rows(gate.shape[0])
    return np.stack([gate, up])[m, i]


# ------------------------------------------------------------------------- norm_rope_q8
def rsqrt_int(a):
    """a >= 0 (numpy int64 or Python integers): (r, h) with 1/sqrt(a) = r * 2**(-14-h); r = 0 for a = 0."""
    a = np.asarray(a, I)
    pos = np.maximum(bits(a) - 1, 0)
    top = np.where(pos >= 15, a >> np.maximum(pos - 15, 0), a << np.maximum(15 - pos, 0))   # 1.15 bits, cut
    base, slope = np.moveaxis(np.array(tab.rsqrt_table(), I)[pos & 1, top >> 10 & 31], -1, 0)
    return np.where(a == 0, 0, (base * 1024 + 512 - slope * (top & 1023)) >> 10), pos >> 1


def sum_of_squares(e, m, deps=(0, 0)):
    """e, m (vectors, beats, 8) of 12-bit numbers: (A, ea) with sum(x**2) + d*eps = A * 4**(ea-138).

    Within a beat and from beat to beat the smaller part is moved to the larger exponent and cut.
    deps = (e, m) stands for m * 2**(16 + 2*(e-138)).
    """
    down = lambda v, n: np.where(n > 31, 0, v >> np.minimum(2 * n, 62))
    a, ea = np.full(e.shape[0], deps[1] << 16, I), np.full(e.shape[0], deps[0], I)
    for b in range(e.shape[1]):
        big = e[:, b].max(-1)
        s = down(m[:, b] ** 2, big[:, None] - e[:, b]).sum(-1)
        new = np.maximum(ea, big)
        a, ea = down(a, new - ea) + down(s, new - big), new
    return a, ea


def angles(pos, freq, fw=36):
    """cos, sin of pos * freq / 2**fw turns, whole numbers with 12 fraction bits."""
    ph = np.array([(int(pos) * int(f) & (1 << fw) - 1) >> (fw - 16) for f in freq], I)
    q, z = ph >> 14, ph & 16383

    def s(z):                                               # quarter wave, middle of the step
        base, slope = np.moveaxis(np.array(tab.sine_table(), I)[z >> 8], -1, 0)
        return (base * 256 + 128 + slope * (z & 255)) >> 8
    a, b = s(z), s(16383 - z)
    cos = np.choose(q, [b, -a, -b, a])
    sin = np.choose(q, [a, b, -a, -b])
    return cos, sin


def from_bf16(code):
    """BF16 code to a 12-bit float; subnormal numbers count as zero."""
    code = np.asarray(code, I)
    return np.where(code >> 7 & 255 == 0, 0, code << 4)


def deps_code(v):
    """d*eps as (e, m) with v = m * 2**(16 + 2*(e-138)), m of 7 to 8 bits: within 0.8 % of v."""
    if v <= 0:
        return 0, 0
    e = math.floor((math.log2(v) - 14) / 2) + 138          # m in 64 .. 256
    m = round(v / 2.0**(16 + 2 * (e - 138)))
    return e, min(m, 255)


def norm_scale(code, gain, deps=(0, 0), plain=False):
    """Vectors of 12-bit floats (codes, (vectors, 8 * beats)) times gain/sqrt(sum of squares + d*eps).

    gain: FP16 codes, same shape. Returns (sign, t, x): value = (-1)**sign * t * 2**x, t below 2**25.
    """
    s, e, m = unpack(code, 12)
    if plain:
        t, k, g = m << 2, np.full(len(code), 138, I), np.full(code.shape, 0x3C00, I)
    else:
        g = np.asarray(gain, I)
        a, ea = sum_of_squares(e.reshape(len(code), -1, 8), m.reshape(len(code), -1, 8), deps)
        r, h = rsqrt_int(a)
        t, k = (m * r[:, None] + 2048) >> 12, ea + h
    ge = g >> 10 & 31
    t = np.where(ge == 0, 0, t * (1024 + (g & 1023)))
    return s ^ (g >> 15 & 1), t, e - k[:, None] + ge - 27


def rotate(s, t, x, cos, sin):
    """Pairs of neighbours of (sign, t, x) turned; cos, sin have one entry per pair (last axis)."""
    n = bits(t)
    ex = np.where(t == 0, -600, x + n - 1)
    top = np.maximum(ex[..., 0::2], ex[..., 1::2])          # exponent of the larger of the two
    # both as multiples of 2**(top-12), cut; t has at most 25 bits
    sh = x - (np.repeat(top, 2, -1) - 12)
    v = np.where(sh >= 0, t << np.clip(sh, 0, 30), t >> np.clip(-sh, 0, 62))
    v = np.where(s == 1, -v, v)
    a, b = v[..., 0::2], v[..., 1::2]
    out = np.stack([a * cos - b * sin, a * sin + b * cos], -1).reshape(t.shape)
    return (out < 0).astype(I), np.abs(out), np.repeat(top, 2, -1) - 24


def to_element(s, t, x):
    """(-1)**s * t * 2**x as an element whose lowest bit also stands for everything below it."""
    n = bits(t)
    d = np.maximum(n - 16, 0)
    m = np.where(n > 16, t >> d | ((t & ((I(1) << d) - 1)) != 0), t << np.maximum(16 - n, 0))
    return s, np.where(t == 0, -512, x + n - 1), np.where(t == 0, 0, m)


def to_e4m3(s, t, x):
    """(-1)**s * t * 2**x to the nearest E4M3 code, ties to even; at most 448; +0 for what rounds to zero."""
    n = bits(t)
    k = np.maximum(n - 4, -9 - x)                           # unit of the result, as a power of two times 2**x
    m = nearest(t, np.minimum(k, 62))
    v = np.where(n - 1 + x > 8, 1 << 20, m << np.clip(k + x + 9, 0, 20))    # in units of 2**-9
    c = np.searchsorted(E4M3, np.minimum(v, E4M3[-1]))
    return np.where(c == 0, 0, c | np.asarray(s, I) << 7)


def e4m3_value(c):
    return np.where(c & 128, -1.0, 1.0) * E4M3[c & 127] / 512.0


def fp16_value(c):
    c = np.asarray(c, I)
    e, f = c >> 10 & 31, c & 1023
    return np.where(c >> 15 & 1, -1.0, 1.0) * np.where(e == 0, f * 2.0**-24, (1024 + f) * np.exp2(e - 25.0))


def fp16_code(x):
    """float64 to FP16, nearest."""
    return np.asarray(x, np.float16).view(np.uint16).astype(I)


def norm_rope(code, gain, deps=(0, 0), plain=False, cos=None, sin=None):
    """Vectors of 12-bit floats to (E4M3 codes, FP4 scales, FP4 codes). cos, sin: 32 numbers, or None."""
    s, t, x = norm_scale(code, gain, deps, plain)
    if cos is not None:
        s, t, x = (np.array(np.broadcast_to(v, code.shape)) for v in (s, t, x))
        s[:, :64], t[:, :64], x[:, :64] = rotate(s[:, :64], t[:, :64], x[:, :64], cos, sin)
    e4 = to_e4m3(s, t, x)
    if code.shape[1] % 16:
        return e4, None, None
    return (e4, *fp4_block(*(v.reshape(len(code), -1, 16) for v in to_element(s, t, x))))


# --------------------------------------------------------------------------- block_topk
FP16_MAX = 0x7BFF


def score16(v, frac=20, exp=0):
    """Whole number v, worth v * 2**(exp-frac), as FP16 (nearest, ties to even, at most 65504) in its sorting code."""
    v = np.asarray(v, I)
    a, sh = np.abs(v), exp - frac
    n = bits(a)
    e = n - 1 + sh                                          # exponent of the value
    unit = np.maximum(e, -14) - 10                          # last place: power of two
    m = nearest(a, np.minimum(unit - sh, 62))
    code = np.where(e > 15, 1 << 20, m + ((np.maximum(e, -14) + 14) << 10))     # the hidden one counts as one step of the exponent
    code = np.minimum(np.where(a == 0, 0, code), FP16_MAX)
    return np.where(v >= 0, 0x8000 + code, np.where(code == 0, 0x8000, 0x7FFF - code))


def score16_value(code):
    code = np.asarray(code, I)
    return np.where(code >= 0x8000, fp16_value(code - 0x8000), -fp16_value(0x7FFF - code))


def topk(scores, own, length, local, k=128, frac=20, exp=0):
    """scores (heads, blocks, windows) exact: list of (score code, block, tokens), best first."""
    code = score16(scores.max(axis=(0, 2))[:own + 1], frac, exp)
    b = np.arange(own + 1)
    code = np.where((b == 0) | (own - b < local), 0xFFFF, code)
    key = np.sort(code << 16 | b)[::-1][:k]
    return [(int(x >> 16), int(x & 65535), length if (x & 65535) == own else 16) for x in key]


# ------------------------------------------------------------- router_top4, expert_lists
def bf16_ratio(num, den):
    """num / den, positive whole numbers of any length, to BF16: nearest, ties to even; below 2**-126: 0."""
    if num << 126 < den:
        return 0
    e = num.bit_length() - den.bit_length()                 # 2**e <= num / den < 2**(e+1), after the next line
    e -= num << max(-e, 0) < den << max(e, 0)
    q, rest = divmod(num << max(7 - e, 0), den << max(e - 7, 0))
    twice = 2 * rest - (den << max(e - 7, 0))
    return (e + 126 << 7) + q + (twice > 0 or (twice == 0 and q & 1))   # q = 128 .. 255 counts the hidden one


def gate_parts(code):
    """12-bit floats x to (w, n, s): sigmoid(x) = w * 2**(-13-n) for the gate, s * 2**-24 for the choice."""
    neg, n, q = sigmoid_parts(code, 12)
    d = (q << 11) >> np.minimum(n, 62)
    return np.where(neg == 1, q, 8192 - (d >> 11)), np.where(neg == 1, n, 0), np.where(neg == 1, d, (1 << 24) - d)


def route(code, bias, k=4):
    """Logits (tokens, experts) as 12-bit floats, biases as whole numbers with 22 fraction bits.

    Returns (experts, gates in BF16), both (tokens, k), best first; of equal sums the lower number.
    """
    w, n, s = gate_parts(code)
    pick = np.argsort(-(s + 4 * np.asarray(bias, I)), axis=1, kind="stable")[:, :k]
    w, n = np.take_along_axis(w, pick, 1), np.take_along_axis(n, pick, 1)
    n = n - n.min(1, keepdims=True)
    total = ((w << 10) >> np.minimum(n, 62)).sum(1)
    gates = [[bf16_ratio(int(a) << 10, int(t) << int(b)) for a, b in zip(wt, nt)] for wt, nt, t in zip(w, n, total)]
    return pick, np.array(gates, I).reshape(pick.shape)


def expert_lists(pick, gates, first, last, rows=32):
    """What the tiles get: (expert, none, row, token, gate, last row of a pass, another pass follows, end) per beat."""
    out = []
    for e in range(first, last + 1):
        who = [(t, int(gates[t, k])) for t, k in zip(*np.nonzero(pick == e))]
        for i, (t, g) in enumerate(who):
            full, end = i % rows == rows - 1, i == len(who) - 1
            out.append((e, 0, i % rows, int(t), g, int(full or end), int(full and not end), int(end and e == last)))
        if not who:
            out.append((e, 1, 0, None, 0, 1, 0, int(e == last)))
    return out
