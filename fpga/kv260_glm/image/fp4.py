"""4-bit weights with one scale per 16: the format of our circuits (fp4_16, cfg_s32 = 0), the published NVFP4 build, and the ways from one to the other.

Our format (rtl/pe_row_fp4.sv: functions mag, sig, ex; tb/m4.py: fp4_int, scale_int):
  code   4 bits {sign, e1 e0, m}: 0 .5 1 1.5 2 3 4 6, sign in bit 3; code 8 is a zero
  scale  8 bits E4M3, sign ignored: E4M3_INT[code & 127] * 2**-9; 0x7F never occurs
  number in the circuit = code * scale; meant is the weight times 2**k with one k for all gates and ups and one for all downs (fields exp_* of eng_const)
NVFP4 (compressed-tensors, compressors/nvfp4/helpers.py and quantization/lifecycle/forward_helpers.py): the same 16 codes, two in a byte with the first one in
  the low half; the same E4M3; weight = code * (weight_scale / weight_global_scale), one FP32 global scale per tensor.
So codes go over unchanged, and only the scale has to take in 2**k / global. That is exact for every scale if the global scale is a power of two and the result
stays at or above 2**-6 (below it E4M3 has fewer bits). Otherwise it is exact only for the scales that happen to fit, and one k serves the whole image.
Counters of what goes wrong: over = scales cut at 448; lost = groups that became zero; small = scales below 2**-6 that were rounded there and did not become
zero: their error can be larger than the 1/17 of the numbers above.
"""
import numpy as np

from repo import VEC

E4M3_INT = VEC.E4M3                                     # codes 0..126 in units of 2**-9
MAG = VEC.MAG                                           # 2 x E2M1
TOP = 126
CUT = 6 * (E4M3_INT[-1] + (E4M3_INT[-1] - E4M3_INT[-2]) / 2)  # a group counts as cut ("over") if its scale would be nearer to the E4M3 number behind 448
VALUE = np.where(np.arange(16) & 8, -0.5, 0.5) * MAG[np.arange(16) & 7]                  # of the 16 codes


def unpack(b):
    """bytes [.., n] -> codes [.., 2 n]"""
    return np.stack([b & 15, b >> 4], -1).reshape(*b.shape[:-1], -1)


def pack(c):
    c = np.asarray(c, np.uint8).reshape(*c.shape[:-1], -1, 2)
    return c[..., 0] | c[..., 1] << 4


def values(packed, scale, k=0):
    """Weights that the circuits see, as float64: exact."""
    s = E4M3_INT[scale] / 512.0 * 2.0**-k
    return VALUE[unpack(packed)] * np.repeat(s, 16, -1)


def nvfp4_values(packed, scale, global_scale):
    """Weights of the published build. The quotient is rounded once, to float64 (the vendor's own code rounds it to float32 or less)."""
    return VALUE[unpack(packed)] * np.repeat(E4M3_INT[scale] / 512.0 / float(np.float64(global_scale)), 16, -1)


class Range(Exception):
    pass


def check_nvfp4(scale, global_scale, name=""):
    g = np.asarray(global_scale, np.float32).reshape(-1)
    if g.size != 1 or not np.isfinite(g[0]) or g[0] <= 0:
        raise Range(f"{name}: global scale {g}")
    if scale.max(initial=0) > TOP:
        raise Range(f"{name}: a scale is negative or not a number")
    return float(g[0])


def rescale_table(global_scale, k):
    """table[old scale code] = nearest code for scale / global * 2**k, ties to even; and which codes come out of range. All comparisons are exact: 18-bit
    numbers times a 24-bit one stay below 2**53."""
    want = E4M3_INT * 2.0**k                            # to be compared with E4M3_INT * global
    mid = (E4M3_INT[:-1] + E4M3_INT[1:]) * float(global_scale)
    low, high = np.searchsorted(mid, 2 * want, "left"), np.searchsorted(mid, 2 * want, "right")       # differ only at a tie
    t = np.where(low == high, low, low + (low & 1))
    over = 2 * want > (E4M3_INT[-1] * 2 + (E4M3_INT[-1] - E4M3_INT[-2])) * float(global_scale)
    lost = (want > 0) & (t == 0)
    return t.astype(np.uint8), over, lost


def shift_table(j):
    """table[code] = code of scale * 2**j, and where that is exact"""
    want = E4M3_INT * 2.0**j
    t = np.minimum(np.searchsorted(E4M3_INT, want), TOP)
    return t.astype(np.uint8), E4M3_INT[t] == want


MODES = ("round", "factor")


def convert(scale, global_scale, k, keep):
    """Scales of a published matrix -> (our scales, factor, counters); weight = code * our scale * 2**-k * factor.
    keep = False: the global scale goes into every scale, rounded to E4M3; factor 1
    keep = True:  scales only move by a whole power of two, as far as that is exact for all of them; what is left is the factor of this matrix, which
                  somebody has to multiply into the result"""
    used = np.bincount(scale.reshape(-1), minlength=256)[:127] > 0
    if not keep:
        t, over, lost = rescale_table(global_scale, k)
        n = np.bincount(scale.reshape(-1), minlength=256)[:127]
        want = E4M3_INT * 2.0**k                        # exact, like the products with the 24 bits of the global scale
        small = (want < 8 * float(global_scale)) & (t > 0) & (E4M3_INT[t] * float(global_scale) != want)
        return t[scale], 1.0, dict(over=int(n[over].sum()), lost=int(n[lost].sum()), small=int(n[small].sum()))
    j = int(np.rint(k - np.log2(global_scale)))
    while j and not shift_table(j)[1][used].all():
        j -= 1 if j > 0 else -1
    return shift_table(j)[0][scale], 2.0 ** (k - j) / global_scale, dict(over=0, lost=0, small=0)


def quantise(w, k):
    """Floats [rows, n] -> (packed codes, scales, counters) by our rounding rule, tb/vec/ref.py fp4_block: the scale is the E4M3 number nearest to largest
    magnitude / 6 (a tie goes up, at least code 1, at most 126), the codes are the nearest to weight / that scale (a tie goes to the even code). Exact for
    float32 and for FP8 times FP32 in float64."""
    w = np.asarray(w, np.float64)
    if not np.isfinite(w).all():
        raise Range("a weight is not a finite number")
    p = np.abs(w).reshape(*w.shape[:-1], -1, 16) * 2.0 ** (k + 9)            # in units of 2**-9, like E4M3_INT
    top = p.max(-1)
    mid = 3.0 * (E4M3_INT[1:-1] + E4M3_INT[2:])
    s = 1 + np.searchsorted(mid, top, side="right")
    unit = E4M3_INT[s][..., None].astype(np.float64)
    c = np.zeros(p.shape, np.uint8)
    for n in range(1, 8):
        border = unit * (MAG[n - 1] + MAG[n])
        c += 4 * p >= border if n % 2 == 0 else 4 * p > border
    c = np.where(c == 0, 0, c | (np.signbit(w).reshape(p.shape) << 3).astype(np.uint8)).astype(np.uint8)
    none = (c == 0).all(-1)
    return pack(c.reshape(w.shape)), s.astype(np.uint8), dict(over=int((top > CUT).sum()), lost=int((none & (top > 0)).sum()),
                                                              small=int((~none & (top < 6 * 8) & (6 * E4M3_INT[s] != top)).sum()))


def block_scales(inv, rows, cols, first=0):
    """weight_scale_inv of the FP8 release, one FP32 per 128 x 128 block -> one factor per weight for the rows first .. first + rows - 1"""
    r = np.arange(first, first + rows) // 128
    return np.repeat(inv.astype(np.float64)[r], 128, 1)[:, :cols]
