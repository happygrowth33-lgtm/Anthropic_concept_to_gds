"""Experts as the hardware sees them: format, layout in flash, exact arithmetic.

MiniMax M4: section 3.3.3 and 4.2 of arXiv 2612.11484 (hidden 7,168, expert hidden
5,120, 384 experts, 4 per token, block-scaled FP4). The report gives 72 bytes per 128
numbers, hence one 8-bit scale per 16; E2M1 and an E4M3 scale are assumptions.

DeepSeek-V4.1-Flash: hidden 5,120, expert hidden 2,304, 384 experts, 6 per token. Its
weights are MXFP4, E2M1 with a power-of-two scale (E8M0) per 32 numbers, as DeepSeek's
own engine states. That engine feeds the experts FP8 activations; the FP4 activations
used here are the variant that vLLM runs on Ascend and that SGLang offers.

The weights are random in both cases: M4's are not released, V4.1-Flash's were not loaded.
"""
import os

import numpy as np

CHANNELS = 16                                    # one expert is spread over one stack
MAG = np.array([0, 1, 2, 3, 4, 6, 8, 12])        # 2 x E2M1


def fp4_int(code):
    """Twice the value of an E2M1 code."""
    return np.where(code & 8, -1, 1) * MAG[code & 7]


def scale_int(code):
    """E4M3 scale x 2**9 as an integer (sign ignored)."""
    e, m = (code >> 3) & 15, code & 7
    return np.where(e == 0, m, (8 + m) << np.maximum(e - 1, 0)).astype(np.int64)


def mxfp4_scale(code, top):
    """E4M3 code of an E8M0 scale, times 2**(8 - top): exact for scales down to 17 powers of two below `top`."""
    k = np.asarray(code) - top + 8
    assert k.min() >= -9 and k.max() <= 8, "the scales of one matrix span more than E4M3 can hold"
    return np.where(k >= -6, (k + 7) << 3, 1 << np.clip(k + 9, 0, 2))


def matmul(w, sw, x, sx):
    """Exact products times 2**20. w: out x in codes, sw: a scale per 16 or 32 along in; x: tok x in, sx: tok x in/16."""
    o, i = w.shape
    sw = np.repeat(sw, i // 16 // sw.shape[1], 1)
    b = i // 16
    dot = np.einsum("obk,tbk->tob", fp4_int(w).reshape(o, b, 16), fp4_int(x).reshape(-1, b, 16)).astype(object)
    return (dot * scale_int(sw).astype(object)[None] * scale_int(sx).astype(object)[:, None]).sum(2)


def pack_groups(w, sw):
    """Lane p, beat k -> 64 bytes: per group of 32 outputs, units of a scale beat and 8 (or 16) weight beats."""
    o, i = w.shape
    b = i // sw.shape[1] // 2                    # weight beats per unit: 8 with a scale per 16, 16 with one per 32
    g, u = o // 32, i // (16 * b)
    d = w.reshape(g, 4, 8, u, b, 16).transpose(1, 0, 3, 4, 2, 5).reshape(4, g, u, b, 64, 2)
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
def parts(hidden, inter):
    """(outputs on this channel, inputs) of the gate+up part and of the down part."""
    return (2 * inter // CHANNELS, hidden), (hidden // CHANNELS, inter)


# hidden and expert hidden size of open models; all but M4 with a scale per 32 weights (MXFP4, by the vendor or by AMD).
# gpt-oss-120b has 2,880 x 2,880: filled up with zeros to whole groups.
OPEN = {"v41f": (5120, 2304), "v4flash": (4096, 2048), "v4pro": (7168, 3072), "k2": (7168, 2048), "k3": (3584, 3072),
        "glm5": (6144, 2048), "qwen35": (4096, 1024), "gptoss": (3072, 3072)}
SHAPES = {"m4": parts(7168, 5120), "small": ((160, 1024), (96, 640)), "small32": ((160, 1024), (96, 768)), **{k: parts(*v) for k, v in OPEN.items()}}
MODEL = os.environ.get("MODEL", "m4")
PER = 16 if MODEL in ("m4", "small") else 32     # numbers per scale
SHAPE = SHAPES[MODEL]
# lane pages of the two parts, and from one expert to the next: the flash image holds two experts that are read again and again;
# with PACK=<n> it holds n of them, one right behind the other, as a real layout would
PAGES = [-(-(o // 32 * (i // (8 * PER)) * (PER // 2 + 1)) // 64) for o, i in SHAPE]
PACK = int(os.environ.get("PACK", 0))
PITCH = sum(PAGES) if PACK else 256
# SEQ=1 (with PACK): the parts of a layer of EXPERTS experts lie in the order in which they are read, gate+up of expert e+1 in front of down of expert e
SEQ = int(os.environ.get("SEQ", 0)) if PACK else 0


def scales_for(rng, n, i, per):
    """Scale codes for n rows of i weights: any E4M3 number, or for MXFP4 recoded powers of two."""
    if per == 16:
        return random_scales(rng, (n, i // 16))
    top = int(rng.integers(20, 250))             # largest E8M0 code of this matrix
    return mxfp4_scale(rng.integers(top - 17, top + 1, (n, i // 32)), top)


def stream_case(shape, tok, seed=20261224, per=PER, sets=1):
    """Weights of two experts, and sets of activations for their two parts. Activation words always carry a scale per 16."""
    rng = np.random.default_rng(seed)
    w = [[(random_codes(rng, (o, i)), scales_for(rng, o, i, per)) for o, i in shape] for _ in range(2)]
    x = [[(random_codes(rng, (tok, i)), np.repeat(scales_for(rng, tok, i, per), per // 16, 1)) for _, i in shape] for _ in range(sets)]
    return w, x


def stream_expected(shape, tok, sets=1):
    """(expert, part, set, group, row) -> the 32 results as the bench prints them."""
    w, x = stream_case(shape, tok, sets=sets)
    out = {}
    for e, k, j in np.ndindex(2, 2, sets):
        y = matmul64(*w[e][k], *x[j][k])
        for g in range(y.shape[1] // 32):
            for t in range(tok):
                v = sum((int(b) & ((1 << 58) - 1)) << (58 * i) for i, b in enumerate(y[t, g * 32:g * 32 + 32]))
                out[e, k, j, g, t] = f"{v:0464x}"
    return out


def matmul64(w, sw, x, sx):
    """matmul() in 64-bit integers: 448 blocks of at most 2304 x 2**18 x 2**18 stay below 2**58."""
    o, i = w.shape
    b = i // 16
    sw = np.repeat(sw, b // sw.shape[1], 1)
    fw, fx = fp4_int(w).reshape(o, b, 16).astype(np.int64), fp4_int(x).reshape(-1, b, 16).astype(np.int64)
    dot = np.einsum("obk,tbk->tob", fw, fx, optimize=True)
    return np.einsum("tob,ob,tb->to", dot, scale_int(sw), scale_int(sx), optimize=True)


def write_res(path):
    """HBM image of the same two experts, 256-byte words, no page padding. Returns (words of an expert, of its gate+up part)."""
    w, _ = stream_case(SHAPE, 1)
    rows = []
    for e in range(2):
        lanes = [pack_groups(*w[e][k]) for k in range(2)]                                   # 4 x beats x 64
        rows += [r[::-1].tobytes().hex() for part in lanes for r in part.transpose(1, 0, 2).reshape(-1, 256)]
    with open(path, "w") as f:
        f.write("\n".join(rows) + "\n")
    return len(rows) // 2, lanes[0].shape[1]


def part_page(e, k, experts):
    """Lane page at which part k of expert e starts; experts: how many a layer has."""
    if not SEQ:
        return e * PITCH + k * PAGES[0]
    first, j = e // experts * experts, e % experts
    if k == 0:
        return first * PITCH + (PAGES[0] + (j - 1) * PITCH if j else 0)
    return first * PITCH + PAGES[0] + (j * PITCH + PAGES[0] if j < experts - 1 else j * PITCH)


def write_mem(path):
    """Flash image: expert e at lane page 256 e, lane p owns every fourth page."""
    w, _ = stream_case(SHAPE, 1)
    mem = np.zeros(((PACK or 2) * PITCH * 4 * 64, 64), np.uint8)
    two = [[to_pages(pack_groups(*w[e][k])) for k in range(2)] for e in range(2)]                           # 4 x beats x 64
    for e, k in np.ndindex(PACK or 2, 2):
        lanes, first = two[e % 2][k], part_page(e, k, int(os.environ.get("EXPERTS", 8)))
        for p in range(4):
            for pg in range(lanes.shape[1] // 64):
                at = ((first + pg) * 4 + p) * 64
                mem[at:at + 64] = lanes[p, pg * 64:pg * 64 + 64]
    with open(path, "w") as f:
        f.write("\n".join(row[::-1].tobytes().hex() for row in mem) + "\n")
