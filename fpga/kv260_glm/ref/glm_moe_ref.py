#!/usr/bin/env python3
"""What is a right result for the expert block of one GLM-5.3-Flash layer.

  part A   block(), experts(), router() ..   the block as the original model defines it, in float64
  part B   ours()                            the routed experts as the circuits of this repository compute them, bit for bit
  compare  python3 glm_moe_ref.py REC.npz --weights DIR [--hw SUMS.npz] [--expect OUT.npz]
           exit code 0: every condition holds, the board's sums among them; 1: one does not, or a file is unusable; 3: all others hold, but no sums of a board were given

REC.npz comes from record_layer.py, DIR holds the checkpoint files (*.safetensors) of the layer. See README.md.

Part A was written from transformers v5.27.1, models/glm5_next/modeling_glm5_next.py; "m:120" below is line 120 of that file. Part B has no arithmetic
of its own: it calls tb/m4.py, tb/vec/ref.py and tb/engine/ref_engine.py, which the benches of rtl/engine compare with, through tools/soc/soc_ref.py.
Needs Python 3.11 or newer, numpy and a checkout of this repository. All matrices are [outputs, inputs]."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import NamedTuple

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools/soc"))
import soc_ref as S                                                     # noqa: E402

VEC, M4, ENG, ATT = S.VEC, S.M4, S.ENG, S.ATT
LIMIT, FACTOR, CHOICES = 10.0, 2.5, 8                                   # swiglu_limit, routed_scaling_factor, num_experts_per_tok (configuration, lines 138, 107, 115)


# ------------------------------------------------------------------------------------------------ published number formats -> exact values
def fp8_values(code, scale):
    """8-bit floats (E4M3) with one FP32 scale per block (128 x 128): value = code x scale. The scale is called weight_scale_inv and is not inverted."""
    code, scale = np.asarray(code, np.uint8), np.atleast_2d(np.asarray(scale, np.float64))
    assert not (code & 127 == 127).any(), "NaN among the weights"
    h, w = code.shape[0] // scale.shape[0], code.shape[1] // scale.shape[1]
    assert (h * scale.shape[0], w * scale.shape[1]) == code.shape, "the scales do not fit the matrix"
    return VEC.e4m3_value(code) * np.repeat(np.repeat(scale, h, 0), w, 1)


def nvfp4_codes(packed):
    """two codes per byte, the first one in the low half. The codes are ours: bit 3 sign, 0 .5 1 1.5 2 3 4 6"""
    p = np.asarray(packed, np.uint8)
    return np.stack([p & 15, p >> 4], -1).reshape(len(p), -1).astype(np.int64)


def fp4_values(code, scale, per=1.0):
    """4-bit codes with an E4M3 scale per 16 along the inputs: value = code x scale x per. Published NVFP4: per = 1 / weight_global_scale"""
    w = VEC.fp4_value(np.asarray(scale, np.int64), np.asarray(code, np.int64).reshape(*scale.shape, 16))
    return w.reshape(code.shape) * per


# ------------------------------------------------------------------------------------------------ part A: the original
def rms_norm(x, gain, eps=1e-5):
    """post_attention_layernorm, m:76-81: its input is the collapsed stream, its output is x, the input of the block"""
    return gain * (x / np.sqrt((x * x).mean(-1, keepdims=True) + eps))


def router(x, w, bias, k=CHOICES, factor=FACTOR):
    """m:164-189 with one group of experts. Returns (chosen experts, their weights, all logits), best first; of equal ones the lower number first"""
    logits = x @ w.T                                                    # 166
    score = 1 / (1 + np.exp(-logits))                                   # 167
    pick = np.argsort(-(score + bias), 1, kind="stable")[:, :k]         # 168, 183: the bias counts for the choice only
    weight = np.take_along_axis(score, pick, 1)                         # 184
    weight = weight / (weight.sum(1, keepdims=True) + 1e-20)            # 185-187
    return pick, weight * factor, logits                                # 188


def mlp(x, gate, up, down, limit=LIMIT):
    """one expert, routed (m:134-137, 143-148) or shared (m:99-105)"""
    g = np.minimum(x @ gate.T, limit)                                   # only from above
    u = np.clip(x @ up.T, -limit, limit)
    return (g / (1 + np.exp(-g)) * u) @ down.T


def experts(x, pick, weight, get, limit=LIMIT):
    """sum over the chosen experts, m:121-141. get(e) gives (gate, up, down) of expert e; only one expert is in memory at a time"""
    y = np.zeros_like(x)
    for e in np.unique(pick):
        t, slot = np.nonzero(pick == e)
        y[t] += mlp(x[t], *get(e), limit) * weight[t, slot, None]
    return y


def block(x, w_router, bias, get, shared):
    """Glm5NextTextMoE.forward, m:206-213: y = routed experts (weights sum to 2.5) + shared expert (weight 1)"""
    pick, weight, _ = router(x, w_router, bias)
    return experts(x, pick, weight, get) + mlp(x, *shared)


def hyper(streams, fn, base, scale, eps=1e-6, iters=20, norm_eps=1e-5):
    """Glm5NextTextHyperConnection.forward, m:292-324. streams [tokens, 4, width] -> (post [tokens, 4], comb [tokens, 4, 4], collapsed [tokens, width])"""
    n, hc, _ = streams.shape
    flat = streams.reshape(n, -1)
    v = (flat / np.sqrt((flat * flat).mean(1, keepdims=True) + norm_eps)) @ fn.T
    pre, post, comb = v[:, :hc] * scale[0] + base[:hc], v[:, hc:2 * hc] * scale[1] + base[hc:2 * hc], v[:, 2 * hc:] * scale[2] + base[2 * hc:]
    sig = lambda a: 1 / (1 + np.exp(-a))
    comb = comb.reshape(n, hc, hc)
    comb = np.exp(comb - comb.max(-1, keepdims=True))
    comb = comb / comb.sum(-1, keepdims=True) + eps
    comb = comb / (comb.sum(-2, keepdims=True) + eps)
    for _ in range(iters - 1):
        comb = comb / (comb.sum(-1, keepdims=True) + eps)
        comb = comb / (comb.sum(-2, keepdims=True) + eps)
    return 2 * sig(post), comb, ((sig(pre) + eps)[..., None] * streams).sum(1)


def expand(streams, post, comb, y):
    """end of the layer, m:1355-1357: every stream gets its share of the block's output y and a mixture of the old streams"""
    return post[..., None] * y[:, None] + comb.transpose(0, 2, 1) @ streams


# ------------------------------------------------------------------------------------------------ what goes into the circuits
class Fp4(NamedTuple):
    """fp4_16: codes [o, i], E4M3 scale codes [o, i/16]. The circuits count code x scale; what it stands for is that times a power of two, see Points"""
    code: np.ndarray
    scale: np.ndarray


class Points(NamedTuple):
    """the three binary points of the expert engine, one set for a layer: cfg_exp_i, cfg_exp_o, cfg_exp_d, -32 .. 31"""
    i: int
    o: int
    d: int


def elements(x):
    """float64 -> sign, exponent, 16-bit number whose lowest bit also stands for everything below it (the input form of fp4_quant)"""
    f, e = np.frexp(np.abs(x))
    f = f * 65536
    m = np.floor(f)
    return (x < 0).astype(np.int64), e.astype(np.int64) - 1, m.astype(np.int64) | (m != f)


class TooLarge(ValueError):
    """numbers that do not fit under the largest scale, 448: the 4-bit form would be cut off silently"""


CUT = 464.0                                                             # a scale above this would be nearer to the number behind 448; the image tool has the same border


def to_fp4(x, shift=0, cut=False):
    """Numbers x 2^shift to fp4_16 with the rule of our own circuit fp4_quant: scale = E4M3 number nearest to max/6, then the nearest code, ties to even.
    Numbers that are too large stop at 448 x 6 in the circuit; here they are an error unless cut = True"""
    top = np.ldexp(np.abs(x).max(initial=0), shift)
    if not cut and top > 6 * CUT: raise TooLarge(f"{top / 6:.4g} is needed as a scale and 448 is the largest: the power of two is too large (shift {shift})")
    code, scale = np.empty(x.shape, np.uint8), np.empty((len(x), x.shape[1] // 16), np.uint8)
    for a in range(0, len(x), 256):                                     # in pieces: the helpers work on 64-bit numbers
        s, c = VEC.fp4_block(*elements(np.ldexp(x[a:a + 256], shift).reshape(-1, x.shape[1] // 16, 16)))
        code[a:a + 256], scale[a:a + 256] = c.reshape(-1, x.shape[1]), s
    return Fp4(code, scale)


def shift_for(top):
    """largest power of two with which numbers up to `top` still fit under the largest scale: top / 6 x 2^shift <= 448"""
    return int(np.floor(np.log2(448 * 6 / top)))


def refit(scale, factor):
    """E4M3 scale codes times `factor`, to the nearest E4M3 code. NVFP4 has a global scale that is no power of two, and our engine has no place for it:
    for gate and up it must go into the scales, because SiLU and the limit need true sizes. Up to 1/16 error per scale"""
    top = VEC.e4m3_value(np.asarray(scale, np.int64)).max() * factor
    if top > CUT: raise TooLarge(f"a scale becomes {top:.4g} and 448 is the largest: the shift of gate and up is too large")
    return ATT.to_e4m3(VEC.e4m3_value(np.asarray(scale, np.int64)) * factor)


def exp_o_for(top, shift_d=0):
    """Binary point of SiLU(gate) x up, for products up to `top`: the largest o that leaves a factor of 4 for other tokens of the layer, top x 4 x 2^o <= 448 x 6.
    Scales have full precision over a factor of 2^15 below that; what is smaller loses digits, so a fixed o costs accuracy when the real sums are small"""
    o = shift_for(4 * top) if top > 0 else 2
    return int(np.clip(o, max(-32, -31 - shift_d), min(31, 32 - shift_d)))          # exp_o and exp_d have six bits


def largest_product(x, pick, get, shift_gu):
    """largest |SiLU(gate) x up| of these tokens without the limit, which today's circuit does not have. x and get(e) as Fp4, as the circuit gets them"""
    top, x = 0.0, fp4_values(*x)
    for e in np.unique(pick):
        g, u = (x[(pick == e).any(1)] @ fp4_values(*m, 2.0**-shift_gu).T for m in get(e)[:2])
        top = max(top, float(np.abs(g * u / (1 + np.exp(-g))).max()))
    return top


def points(shift_gu, shift_d, o):
    """Binary points for weights stored times 2^shift and activations stored as they are. o: see exp_o_for()"""
    p = Points(-shift_gu, o, -shift_d - o)
    assert all(-32 <= v <= 31 for v in p), f"binary points {p} do not fit into six bits"
    return p


def gate_words(weight, factor=1.0):
    """weights of the chosen experts to the BF16 words of the choices. Software writes them, so 2.5 is in them already. factor: whatever the scales of a down
    matrix could not take, one number per (token, slot); the down part is linear, so this costs nothing but the rounding of the word"""
    return VEC.from_float(np.asarray(weight, np.float64) * factor)


# ------------------------------------------------------------------------------------------------ part B: our circuits
def ours(x, pick, gate, get, p, limit=None, seen=None):
    """The expert engine: the same calls in the same order as eng_layer() of tools/soc/soc_ref.py.

    x: Fp4 activations of all tokens; pick, gate: experts and BF16 gates [tokens, slots]; get(e): (gate, up, down) as Fp4; p: Points.
    limit: None is today's circuit. 10.0 is what a repaired circuit must deliver. 10 is a BF16 number and rounding keeps the order, so it makes no difference
    whether the circuit limits before or after gate and up are rounded to BF16.
    seen: a dict that collects how often a sum lies beyond +-10 (the limit acts, whether or not the circuit has one).
    Returns the sums as FP32 codes [tokens, outputs], added in the order of the slots: the numbers on o_data of rtl/engine/expert_engine.sv"""
    n, k = pick.shape
    down = np.zeros((n, k, x.code.shape[1]), np.int64)
    xc, xs = x.code.astype(np.int64), x.scale.astype(np.int64)
    for e in np.unique(pick):
        t, slot = np.nonzero(pick == e)
        w = [(m.code.astype(np.int64), m.scale.astype(np.int64)) for m in get(e)]
        g, u = (M4.matmul64(*w[j], xc[t], xs[t]) for j in (0, 1))       # exact, unit 2^(p.i - 20)
        top = round(LIMIT * 2.0**(20 - p.i))
        if seen is not None:
            for name, hit in (("gate", g > top), ("up", np.abs(u) > top), ("numbers", np.ones_like(g, bool))): seen[name] = seen.get(name, 0) + int(hit.sum())
        if limit is not None:
            top = round(limit * 2.0**(20 - p.i))
            g, u = np.minimum(g, top), np.clip(u, -top, top)
        sa, act = VEC.swiglu(g.reshape(len(t), -1, 16), u.reshape(len(t), -1, 16), p.i, p.o)
        down[t, slot] = VEC.from_fixed(M4.matmul64(*w[2], act.reshape(len(t), -1), sa), 20, 8, p.d)
    return np.stack([ENG.reduce(gate[i], down[i]) for i in range(n)])


def formats_alone(x, pick, weight, get, p, limit=LIMIT):
    """the original with nothing but our three 4-bit steps (weights, x, SiLU(gate) x up); every sum and every product exact. What ours() differs from this is
    the error of our arithmetic, what this differs from the original is the price of the number format.
    Returns the parts of the single experts, weights included: [tokens, slots, outputs]"""
    def one(x, w):
        g, u = np.minimum(x @ w[0].T, limit), np.clip(x @ w[1].T, -limit, limit)
        return fp4_values(*to_fp4(g / (1 + np.exp(-g)) * u, p.o)) @ w[2].T
    y, x = np.zeros((*pick.shape, x.shape[1])), fp4_values(*to_fp4(x))
    for e in np.unique(pick):
        t, slot = np.nonzero(pick == e)
        w = [fp4_values(*m, per) for m, per in zip(get(e), (2.0**p.i, 2.0**p.i, 2.0**p.d))]
        y[t, slot] = one(x[t], w) * weight[t, slot, None]
    return y


def expert_factors(pick, parts, want):
    """Least squares: want = sum over the experts of factor[e] x part of e. Returns (experts, factors, their standard errors). An expert that was read right has a
    factor close to 1; one wrong expert among eight is hardly visible in the error of the whole sum, but its factor is far off"""
    names, at = np.unique(pick, return_inverse=True)
    at = at.reshape(pick.shape)
    a, b = np.zeros((len(names),) * 2), np.zeros(len(names))
    for i, c, y in zip(at, parts, want): a[np.ix_(i, i)] += c @ c.T; b[i] += c @ y
    inv = np.linalg.pinv(a, hermitian=True)
    f = inv @ b
    rest = sum(((y - f[i] @ c)**2).sum() for i, c, y in zip(at, parts, want)) / max(1, want.size - len(names))
    return names, f, np.sqrt(np.maximum(rest * np.diag(inv), 0))


def fp32(codes): return np.asarray(codes, np.uint32).view(np.float32).astype(np.float64)
def final(codes): return VEC.value(S.to_bf16(fp32(codes)))              # what the engine adapter stores: BF16


def our_norm(y, gain, eps=1e-5):
    """norm unit (rtl/vec/norm_rope_unit.sv): collapsed stream in BF16 -> (x as E4M3 codes, x as Fp4). It divides by the root of the sum, not of the mean"""
    n = y.shape[1]
    e4, s, c = VEC.norm_rope(VEC.from_bf16(VEC.from_float(y)), np.broadcast_to(VEC.fp16_code(np.sqrt(n) * gain), y.shape), VEC.deps_code(n * eps))
    return e4, Fp4(c.reshape(len(y), -1).astype(np.uint8), s.astype(np.uint8))


def our_router(x_e4m3, w, bias, k=CHOICES):
    """router matrix in an attention tile (E4M3 x E4M3, one power of two for the matrix), BF16 logits, then router_top4 (k = 8 needs two passes of it).
    The gates sum to 1: this circuit has no factor 2.5"""
    shift = int(np.floor(np.log2(448 / np.abs(w).max())))
    y = np.rint(S.E4[x_e4m3] @ S.E4[ATT.to_e4m3(np.ldexp(w, shift))].T).astype(np.int64)
    logits = VEC.from_fixed(y, 18, 8, -shift)
    return VEC.route(VEC.from_bf16(logits), np.rint(np.asarray(bias) * 2.0**22).astype(np.int64), k)


# ------------------------------------------------------------------------------------------------ checkpoint files
class Checkpoint:
    """Reads single tensors of *.safetensors files: eight bytes length, JSON header, data. NAMES ARE NOT CONFIRMED: nobody here has seen the released files.
    They follow transformers conversion_mapping.py 864-876 and compressed-tensors"""
    PRE = ("model.language_model.layers.", "model.layers.")
    TYPE = {"F8_E4M3": "u1", "U8": "u1", "I8": "u1", "BF16": "<u2", "F16": "<f2", "F32": "<f4", "F64": "<f8"}

    def __init__(self, folder):
        self.at = {}
        for f in sorted(Path(folder).glob("*.safetensors")):
            with open(f, "rb") as h:
                n = int.from_bytes(h.read(8), "little")
                for k, v in json.loads(h.read(n)).items():
                    if k != "__metadata__": self.at[k] = (f, 8 + n + v["data_offsets"][0], v["dtype"], v["shape"])
        assert self.at, f"no *.safetensors in {folder}"

    def raw(self, name):
        f, at, kind, shape = self.at[name]
        return kind, np.fromfile(f, self.TYPE[kind], int(np.prod(shape)), offset=at).reshape(shape)

    def plain(self, name):
        kind, a = self.raw(name)
        assert kind in ("BF16", "F16", "F32", "F64"), f"{name} is {kind}"
        return VEC.value(a) if kind == "BF16" else a.astype(np.float64)

    def find(self, layer, rest):
        for p in self.PRE:
            if f"{p}{layer}.{rest}" in self.at: return f"{p}{layer}.{rest}"
        raise KeyError(f"layer {layer}: no tensor {rest}")

    def matrix(self, layer, module):
        """-> ("values", numbers) or ("nvfp4", codes, scale codes, global scale)"""
        try: name = self.find(layer, module + ".weight_packed")
        except KeyError: name = self.find(layer, module + ".weight")
        m = name.rsplit(".", 1)[0]
        kind, a = self.raw(name)
        if name.endswith("_packed"):
            return "nvfp4", nvfp4_codes(a), self.raw(m + ".weight_scale")[1].reshape(len(a), -1), float(self.plain(m + ".weight_global_scale").ravel()[0])
        if kind == "F8_E4M3":
            s = next(m + s for s in (".weight_scale_inv", ".weight_scale", ".scale") if m + s in self.at)
            return "values", fp8_values(a, self.plain(s))
        return "values", self.plain(name)

    def expert(self, layer, e, parts=("gate_proj", "up_proj", "down_proj")):
        return [self.matrix(layer, f"mlp.experts.{e}.{p}") for p in parts]


def exact(m): return m[1] if m[0] == "values" else fp4_values(m[1], m[2], 1 / m[3])


class Loaded:
    """The experts of a layer, from a checkpoint to what the circuits read, one at a time. shifts: (gate and up, down), powers of two that hold for the whole layer;
    left out, they are taken from the experts `need`, so an image made with other shifts has other scales: give the shifts of the image.
    room: converted experts that stay in memory, 28 MB each."""

    def __init__(self, ck, layer, need, shifts=None, room=16):
        self.ck, self.layer = ck, layer
        if shifts is None:
            top = np.zeros(2)
            for e in need:
                a, b, c = (np.abs(exact(m)).max() for m in ck.expert(layer, e))
                top = np.maximum(top, (max(a, b), c))
            shifts = [shift_for(t) for t in top]
        self.shifts, self.sha, self.kept, self.room = tuple(int(s) for s in shifts), {}, {}, room

    def values(self, e): return [exact(m) for m in self.ck.expert(self.layer, e)]

    def factor(self, e):
        """what the published scales of the down matrix leave for the gate word"""
        m, = self.ck.expert(self.layer, e, ("down_proj",))
        return 1.0 if m[0] == "values" else 2.0**self.shifts[1] / m[3]

    def fp4(self, e):
        if e in self.kept: return self.kept[e]
        out = []
        for j, m in enumerate(self.ck.expert(self.layer, e)):
            shift = self.shifts[j == 2]
            if m[0] == "values": out.append(to_fp4(m[1], shift))
            else: out.append(Fp4(m[1].astype(np.uint8), refit(m[2], 2.0**shift / m[3]) if j < 2 else m[2].astype(np.uint8)))
        self.sha[int(e)] = hashlib.sha256(b"".join(a.tobytes() for m in out for a in m)).hexdigest()[:16]
        if len(self.kept) >= self.room: self.kept.pop(next(iter(self.kept)))
        self.kept[e] = out
        return out


# ------------------------------------------------------------------------------------------------ recorded layer
def error(got, want):
    """size of the difference / size of the wanted numbers, over all tokens"""
    return float(np.sqrt(((got - want)**2).sum() / (want**2).sum()))


def read_record(path):
    z = np.load(path, allow_pickle=False)
    r = {k: z[k] for k in z.files}
    r["meta"] = json.loads(str(r["meta"]))
    n, d = r["x"].shape
    for k, shape in (("pick", (n, CHOICES)), ("weight", (n, CHOICES)), ("routed", (n, d)), ("shared", (n, d)), ("y", (n, d))):
        assert r[k].shape == shape, f"{k} has shape {r[k].shape}, not {shape}"
        if k != "pick": assert np.isfinite(r[k]).all(), f"{k} holds numbers that are not finite"
    assert (np.diff(np.sort(r["pick"], 1), axis=1) > 0).all(), "an expert is chosen twice"
    assert np.allclose(r["weight"].sum(1), FACTOR, rtol=1e-2), "the recorded weights must hold the factor 2.5"
    return r


def compare(rec, loaded, hw=None, say=print, exp_o=None):
    """Numbers of the board test. Returns (result, arrays for the board). exp_o: left out, it is chosen from the recording"""
    x, pick, weight = rec["x"].astype(np.float64), rec["pick"].astype(np.int64), rec["weight"].astype(np.float64)
    res = {"A: recorded routed part": error(experts(x, pick, weight, loaded.values), rec["routed"])}
    xq = to_fp4(x)
    top = largest_product(xq, pick, loaded.fp4, loaded.shifts[0])
    p = points(*loaded.shifts, exp_o_for(top, loaded.shifts[1]) if exp_o is None else exp_o)
    if top * 2.0**p.o > 6 * CUT: raise TooLarge(f"SiLU(gate) x up reaches {top:.4g}: exp_o = {p.o} is too large")
    factor = {e: loaded.factor(e) for e in np.unique(pick)}
    gate = gate_words(weight, np.vectorize(factor.get)(pick))
    parts = formats_alone(x, pick, weight * np.vectorize(factor.get)(pick), loaded.fp4, p)
    alone = parts.sum(1)
    res["4-bit formats alone: recorded routed part"] = error(alone, rec["routed"])
    names, f, sigma = expert_factors(pick, parts, rec["routed"].astype(np.float64))
    bad = np.maximum(np.abs(f - 1) - 4 * sigma, 0)                      # what four standard errors do not explain
    worst = int(np.argmax(bad))
    res["expert furthest from the recording: number"], res["  its factor, should be 1"], res["  distance from 1 beyond 4 standard errors"] = int(names[worst]), float(f[worst]), float(bad[worst])
    seen, out = {}, dict(x_code=xq.code, x_scale=xq.scale, pick=pick, gate=gate.astype(np.uint16), points=np.array(p), shifts=np.array(loaded.shifts))
    for name, limit in (("today", None), ("limit", LIMIT)):
        out["sum_" + name] = ours(xq, pick, gate, loaded.fp4, p, limit, seen if limit is None else None)
        y = final(out["sum_" + name])
        res[f"B {name}: recorded routed part"] = error(y, rec["routed"])
        res[f"B {name} + recorded shared expert: recorded block"] = error(y + rec["shared"], rec["y"])
    res["B limit: 4-bit formats alone"] = error(final(out["sum_limit"]), alone)
    res["sums beyond the limit, gate"], res["sums beyond the limit, up"] = (seen[k] / seen["numbers"] for k in ("gate", "up"))
    if hw is not None:
        which = str(hw["which"]) if "which" in hw else "today"
        assert which in ("today", "limit"), f"which = {which} in the file of the board; it must be today or limit"
        if "points" in hw: assert tuple(int(v) for v in hw["points"]) == p, f"the board ran with binary points {hw['points']}, this comparison uses {tuple(p)}: see --shifts and --exp-o"
        got, want = np.asarray(hw["sum"], np.uint32), out["sum_" + which]
        assert got.shape == want.shape, f"sums of the board have shape {got.shape}, not {want.shape}"
        res["wrong sums of the board"] = int((got != want).sum())
    for k, v in res.items(): say(f"{k:55s} {v:.6g}")
    out["experts"] = json.dumps(loaded.sha)
    return res, out


def verdict(res, original):
    """The pass conditions of the board test: list of (text, passed); passed is None when the board's sums are missing. original: the weights are those the
    recording ran with (FP8 or BF16), not the 4-bit build. Where the bounds come from: README.md, section 4. A number that is not finite fails"""
    out = [("the 4-bit weights give the recorded result within 40 %: they are read right", res["4-bit formats alone: recorded routed part"] < 0.40),
           ("every single expert has its share of the recorded result (factor within 0.25 of 1)", res["  distance from 1 beyond 4 standard errors"] < 0.25),
           ("our arithmetic adds less than 4 % to the 4-bit formats", res["B limit: 4-bit formats alone"] < 0.04)]
    if original: out.insert(0, ("part A with these weights gives the recorded result within 1 %", res["A: recorded routed part"] < 0.01))
    out.append(("every sum of the board has the right bits", res["wrong sums of the board"] == 0 if "wrong sums of the board" in res else None))
    return out


def exit_code(checks):
    good = [g for _, g in checks]
    return 1 if any(g is not None and not g for g in good) else 3 if None in good else 0


def main():
    a = argparse.ArgumentParser(description="compares a recorded layer, our reference and the sums of the board")
    a.add_argument("record"); a.add_argument("--weights", required=True); a.add_argument("--tokens", type=int, default=0, help="only the first so many tokens")
    a.add_argument("--shifts", help="gate+up,down: the powers of two of the flash image; otherwise chosen from the experts in use")
    a.add_argument("--exp-o", type=int, help="binary point of SiLU(gate) x up; otherwise chosen from the recording. The engine must run with the `points` of --expect")
    a.add_argument("--hw", help=".npz with `sum` [tokens, width], FP32 codes as the engine delivers them, `which` = today or limit, and `points`. Without it the exit code is 3")
    a.add_argument("--expect", help="write inputs and expected sums for the bench and the board")
    a = a.parse_args()
    rec = read_record(a.record)
    if a.tokens: rec = {k: v[:a.tokens] if k != "meta" else v for k, v in rec.items()}
    print(f"{rec['meta'].get('model')}, layer {rec['meta']['layer']}, {len(rec['x'])} tokens")
    loaded = Loaded(Checkpoint(a.weights), rec["meta"]["layer"], np.unique(rec["pick"]), a.shifts and [int(s) for s in a.shifts.split(",")])
    try: res, out = compare(rec, loaded, np.load(a.hw) if a.hw else None, exp_o=a.exp_o)
    except TooLarge as e:
        print("FAIL  numbers are cut off:", e); sys.exit(1)
    print(f"shifts {loaded.shifts}, exp_i, exp_o, exp_d = {out['points'].tolist()}")
    if a.expect: np.savez(a.expect, **out)
    checks = verdict(res, loaded.ck.expert(loaded.layer, rec["pick"][0, 0], ("down_proj",))[0][0] == "values")
    for text, good in checks: print("NOT CHECKED" if good is None else "PASS " if good else "FAIL ", text)
    code = exit_code(checks)
    print({0: "PASSED", 1: "FAILED", 3: "INCOMPLETE: no sums of the board were given (--hw)"}[code])
    sys.exit(code)


if __name__ == "__main__":
    main()
