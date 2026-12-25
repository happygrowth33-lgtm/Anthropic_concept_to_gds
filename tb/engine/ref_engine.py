"""What the engine computes, as arithmetic on whole arrays.

  gate, up      exact sums of codes times codes times scales (tb/m4.py)
  down inputs   Q4(SiLU(gate) * up), tb/vec/ref.py
  down results  exact sums, rounded to BF16 (nearest, ties to even)
  output        ((g0 * d0) + g1 * d1) + ...  over the token's experts on this stack, in the order of its choices;
                a product of two BF16 numbers is exact in FP32, every sum is rounded to FP32 (nearest, ties to even)
FP32 here is IEEE single precision with two simplifications: anything smaller than 2**-126 is +0, anything too
large is the largest finite number. The steps below are done by the processor's own IEEE arithmetic.
"""
import numpy as np

TINY, HUGE = np.float32(2.0**-126), np.finfo(np.float32).max


def clean(x):
    x = np.where(np.abs(x) < TINY, np.float32(0), x)
    return np.clip(x, -HUGE, HUGE).astype(np.float32)


def bf16(code):
    """BF16 codes as FP32 numbers; exponent field 0 is zero, 255 is not used."""
    code = np.asarray(code, np.uint32)
    return np.where(code >> 7 & 255 == 0, np.float32(0), (code << 16).view(np.float32))


def mul(gate, d):
    with np.errstate(all="ignore"):
        return clean(bf16(gate) * bf16(d))


def add(a, b):
    with np.errstate(all="ignore"):
        return clean(np.float32(a) + np.float32(b))


def reduce(gates, down):
    """gates (k), down (k, n) as BF16 codes -> n sums as FP32 codes."""
    total = np.zeros(np.shape(down)[1:], np.float32)
    for g, d in zip(gates, down):
        total = add(total, mul(g, d))
    return (total + np.float32(0)).view(np.uint32)          # +0 instead of -0
