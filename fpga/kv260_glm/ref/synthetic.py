"""Made-up weights and inputs with the shapes and the spread of real ones, and the published formats written the way the converters write them.

Why these distributions: trained weights look normal but have heavier tails (arXiv 2509.23202v1, text on its fits of Llama-3.1-8B-Instruct); Student's t with 8
degrees of freedom has that (excess kurtosis 1.5; a normal distribution has 0). Rows differ in size (log-normal, 0.25), and so do the channels of x (log-normal,
0.5), because x is a normalised vector times a learned gain per channel. Experts that a router chooses see inputs they fit, so their sums can be larger than
random ones: the size of the gate and up sums, `rms`, is therefore an input, not a result. What it is in GLM-5.3-Flash, nobody here knows."""
import json

import glm_moe_ref as G
import numpy as np


def weights(r, outs, ins, rms=1.0):
    """[outs, ins]; for an input with unit rms the sums have the size `rms`"""
    w = r.standard_t(8, (outs, ins)) * np.sqrt(6 / 8) * np.exp(0.25 * r.normal(size=(outs, 1)))
    return w * rms / np.sqrt((w * w).mean() * ins)


def inputs(r, tokens, width, outliers=0):
    gain = np.exp(0.5 * r.normal(size=width))
    if outliers: gain[r.choice(width, outliers, False)] *= 30           # a few channels that are large for every token
    x = r.normal(size=(tokens, width)) * gain
    return bf16(x / np.sqrt((x * x).mean(1, keepdims=True)))


def bf16(x): return G.VEC.value(G.VEC.from_float(x))


def to_fp8(w, block=128):
    """codes and FP32 scales of blocks: the largest number of a block becomes 448"""
    h, n = w.shape[0] // block, w.shape[1] // block
    s = (np.abs(w).reshape(h, block, n, block).max((1, 3)) / 448).astype(np.float32)
    return G.ATT.to_e4m3(w / np.repeat(np.repeat(s.astype(float), block, 0), block, 1)), s


def nvfp4_global(*w): return float(np.float32(448 * 6 / max(np.abs(a).max() for a in w)))


def to_nvfp4(w, g):
    """compressed-tensors: local scale = E4M3(max/6 x global), code = nearest(w x global / local), first code in the low half of a byte"""
    q = G.to_fp4(w * g)
    return q.code[:, ::2] | q.code[:, 1::2] << 4, q.scale


def write_safetensors(path, tensors):
    """{name: (dtype, array)}"""
    head, at = {}, 0
    for k, (kind, a) in tensors.items():
        head[k] = dict(dtype=kind, shape=list(a.shape), data_offsets=[at, at + a.nbytes]); at += a.nbytes
    h = json.dumps(head).encode()
    with open(path, "wb") as f:
        f.write(len(h).to_bytes(8, "little") + h)
        for _, a in tensors.values(): f.write(a.tobytes())
