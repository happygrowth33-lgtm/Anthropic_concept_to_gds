"""MiniMax M4 experts as the hardware sees them: format, layout, exact arithmetic.

Shape: section 3.3.3 and 4.2 of arXiv 2612.11484 (hidden 7,168, expert hidden 5,120,
384 experts, 4 per token, block-scaled FP4). The report gives 72 bytes per 128
numbers, hence one 8-bit scale per 16; E2M1 and an E4M3 scale are assumptions, and
the weights here are random, because the real ones are not released.
"""
import numpy as np

HIDDEN, INTER, EXPERTS, TOPK = 7168, 5120, 384, 4
CHANNELS = 16                                    # one expert is spread over one stack
MAG = np.array([0, 1, 2, 3, 4, 6, 8, 12])        # 2 x E2M1


def fp4_int(code):
    """Twice the value of an E2M1 code."""
    return np.where(code & 8, -1, 1) * MAG[code & 7]


def scale_int(code):
    """E4M3 scale x 2**9 as an integer (sign ignored)."""
    e, m = (code >> 3) & 15, code & 7
    return np.where(e == 0, m, (8 + m) << np.maximum(e - 1, 0)).astype(np.int64)


def matmul(w, sw, x, sx):
    """Exact products times 2**20. w: out x in codes, sw: out x in/16; x: tok x in, sx: tok x in/16."""
    o, i = w.shape
    b = i // 16
    dot = np.einsum("obk,tbk->tob", fp4_int(w).reshape(o, b, 16), fp4_int(x).reshape(-1, b, 16)).astype(object)
    return (dot * scale_int(sw).astype(object)[None] * scale_int(sx).astype(object)[:, None]).sum(2)


def pack_groups(w, sw):
    """Lane p, beat k -> 64 bytes: per group of 32 outputs, units of a scale beat and 8 weight beats."""
    o, i = w.shape
    g, u = o // 32, i // 128
    d = w.reshape(g, 4, 8, u, 8, 16).transpose(1, 0, 3, 4, 2, 5).reshape(4, g, u, 8, 64, 2)
    d = (d[..., 0] | d[..., 1] << 4).astype(np.uint8)
    s = sw.reshape(g, 4, 8, u, 8).transpose(1, 0, 3, 4, 2).reshape(4, g, u, 1, 64).astype(np.uint8)
    return np.concatenate([s, d], 3).reshape(4, -1, 64)


def to_pages(beats):
    """Pad every lane to whole 4 KiB pages."""
    n = -beats.shape[1] % 64
    return np.concatenate([beats, np.zeros((4, n, 64), np.uint8)], 1)


def pack_x(x, sx):
    """72-bit activation words of one token: {scale, 16 codes}."""
    c = x.reshape(-1, 16).astype(object)
    v = sum(c[:, k] << (4 * k) for k in range(16))
    return v | (sx.astype(object) << 64)


def random_codes(rng, shape):
    return rng.integers(0, 16, shape)


def random_scales(rng, shape, lo=0, hi=0x7E):
    return rng.integers(lo, hi + 1, shape)      # 0x7F is NaN


def signed(v, bits):
    return v - (1 << bits) if v >> (bits - 1) else v


# ------------------------------------------------ two experts in flash, read again and again
# (outputs on this channel, inputs) of the gate+up part and of the down part
FULL = ((2 * INTER // CHANNELS, HIDDEN), (HIDDEN // CHANNELS, INTER))
SMALL = ((160, 1024), (96, 640))                 # same structure, for quick functional tests
PITCH = 256                                      # lane pages from one expert to the next


def stream_case(shape, tok, seed=20261224):
    """Weights of two experts and the activations of their two parts."""
    rng = np.random.default_rng(seed)
    w = [[(random_codes(rng, (o, i)), random_scales(rng, (o, i // 16))) for o, i in shape] for _ in range(2)]
    x = [(random_codes(rng, (tok, i)), random_scales(rng, (tok, i // 16))) for _, i in shape]
    return w, x


def stream_expected(shape, tok):
    """(expert, part, group, row) -> the 32 results as the bench prints them."""
    w, x = stream_case(shape, tok)
    out = {}
    for e in range(2):
        for k in range(2):
            y = matmul64(*w[e][k], *x[k])
            for g in range(y.shape[1] // 32):
                for t in range(tok):
                    v = sum((int(b) & ((1 << 58) - 1)) << (58 * i) for i, b in enumerate(y[t, g * 32:g * 32 + 32]))
                    out[e, k, g, t] = f"{v:0464x}"
    return out


def matmul64(w, sw, x, sx):
    """matmul() in 64-bit integers: 448 blocks of at most 2304 x 2**18 x 2**18 stay below 2**58."""
    o, i = w.shape
    b = i // 16
    fw, fx = fp4_int(w).reshape(o, b, 16).astype(np.int64), fp4_int(x).reshape(-1, b, 16).astype(np.int64)
    dot = np.einsum("obk,tbk->tob", fw, fx, optimize=True)
    return np.einsum("tob,ob,tb->to", dot, scale_int(sw), scale_int(sx), optimize=True)


def write_mem(path, small=False):
    """Flash image: expert e at lane page 256 e, lane p owns every fourth page."""
    shape = SMALL if small else FULL
    w, _ = stream_case(shape, 1)
    mem = np.zeros((2 * PITCH * 4 * 64, 64), np.uint8)
    for e in range(2):
        lanes = np.concatenate([to_pages(pack_groups(*w[e][k])) for k in range(2)], 1)     # 4 x beats x 64
        n = lanes.shape[1] // 64
        for p in range(4):
            for pg in range(n):
                at = ((e * PITCH + pg) * 4 + p) * 64
                mem[at:at + 64] = lanes[p, pg * 64:pg * 64 + 64]
    with open(path, "w") as f:
        f.write("\n".join(row[::-1].tobytes().hex() for row in mem) + "\n")
