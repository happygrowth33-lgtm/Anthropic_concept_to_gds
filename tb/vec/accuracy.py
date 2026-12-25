#!/usr/bin/env python3
"""How far the function units are from the mathematics: ref.py against float64.

  python tb/vec/accuracy.py          writes results/vec_accuracy.json

ref.py is bit-exact with the RTL (that is what the benches show), so what holds here holds for
the hardware. Errors are in units of the last place (ulp) of the exact result in the output
format, unless stated otherwise. "as rounded" is the share of results equal to the exact value
rounded once. The random inputs are normal numbers of the size such layers have; the released
reports give no statistics of real ones.
"""
import json
import os
from pathlib import Path

import numpy as np
import ref

OUT = Path(os.environ.get("RESULTS", Path(__file__).resolve().parents[2] / "results"))
r = np.random.default_rng(20261224)
INF = float("inf")


def ulp(v, digits, low=-126, high=INF):
    """Distance of neighbouring numbers around v: digits = bits of fraction, low = smallest exponent, high = largest."""
    return np.exp2(np.clip(np.floor(np.log2(np.maximum(np.abs(v), 1e-300))), low, high) - digits)


def summary(err, **more):
    err = np.asarray(err)
    return dict(largest=round(float(err.max()), 4), mean=round(float(err.mean()), 4), p99=round(float(np.quantile(err, 0.99)), 4), n=int(err.size), **more)


def log2(v):
    return round(float(np.log2(v)), 2)


def wrong_way(y, rising=True):
    """Neighbours in the wrong order, y in the order of rising inputs. An approximation in pieces could do that."""
    return int(((np.diff(y) < 0) if rising else (np.diff(y) > 0)).sum())


def e4m3_nearest(v):
    """float64 to the nearest E4M3 value, ties to even, at most 448."""
    u = ulp(v, 3, -6, 8)
    return np.clip(np.rint(v / u) * u, -448, 448)


def nearest_block(value, scale, codes, bias=0.0):
    """Is every code the nearest one, and the scale nearest to max/6? By trying all of them, in float64 (exact here)."""
    grid = ref.MAG / 2.0
    dist = np.abs(np.abs(value)[..., None] - scale[..., None, None] * grid)
    got = np.take_along_axis(dist, (codes & 7)[..., None], -1)[..., 0]
    scales = ref.E4M3[1:] / 512.0
    six = np.abs(6 * scales - np.abs(value).max(-1)[..., None])
    return bool((got == dist.min(-1)).all()), bool((np.abs(6 * scale - np.abs(value).max(-1)) == six.min(-1)).all())


def functions():
    code = np.arange(1 << 16)
    code = code[(code >> 7 & 255) < 255]
    x = ref.value(code)
    with np.errstate(over="ignore"):
        y = np.where(x < -700, 0, x / (1 + np.exp(-np.maximum(x, -700))))
    got = ref.value(ref.silu(code))
    big = np.abs(y) >= 2.0**-126
    err = np.abs(got - y)[big] / ulp(y[big], 7)
    silu = summary(err, as_rounded=round(float((got == ref.value(ref.from_float(y)))[big].mean()), 4), below_2_to_minus_126="0 or the smallest number"
                   if set(np.unique(np.abs(got[~big]))) <= {0.0, 2.0**-126} else "WRONG")
    order = np.argsort(x, kind="stable")
    x, got = x[order], got[order]                           # falls to its smallest value at -1.2785, rises from there
    silu["steps_in_the_wrong_direction"] = wrong_way(got[x < -1.2785], False) + wrong_way(got[x > -1.2784])

    code = np.arange(1 << 20)
    code = code[(code >> 11 & 255) < 127 + 7]               # from 128 on the result is below 2**-184
    a = np.abs(ref.value(code, 12))
    _, n, q = ref.sigmoid_parts(code, 12)
    rel = np.abs(q * np.exp2(-13.0 - n) * (1 + np.exp(a)) - 1)
    sig = dict(largest_relative_error=f"2**{log2(rel.max())}", rms=f"2**{log2(np.sqrt((rel**2).mean()))}", n=int(rel.size))
    order = np.argsort(ref.value(code, 12), kind="stable")  # the score that the router compares, both signs
    sig["router_scores_in_the_wrong_order"] = wrong_way(ref.gate_parts(code)[2][order])

    a = np.arange(1 << 15, 1 << 16)
    rel = []
    for pos in (36, 37):
        for low in (0, (1 << pos - 15) - 1):                # what is cut: nothing, or as much as possible
            v = (a << pos - 15) + low
            m, h = ref.rsqrt_int(v)
            rel.append(np.abs(m * np.exp2(-14.0 - h) * np.sqrt(v.astype(float)) - 1))
    rel = np.concatenate(rel)
    root = dict(largest_relative_error=f"2**{log2(rel.max())}", rms=f"2**{log2(np.sqrt((rel**2).mean()))}", n=int(rel.size))
    m, h = ref.rsqrt_int(np.concatenate([a << 21, a << 22]))
    y = m * np.exp2(-14.0 - h)
    root |= dict(steps_in_the_wrong_direction=wrong_way(y, False), of=len(y) - 1, largest_of_them=f"2**{log2((np.diff(y) / y[1:]).max())} of the value")

    cos, sin = ref.angles(1, np.arange(1 << 16) << 20)
    err = []
    for end in (0, 1):                                      # the phase is cut: both ends of what it stands for
        phi = (np.arange(1 << 16) + end) * 2 * np.pi / 65536
        err += [cos / 4096 - np.cos(phi), sin / 4096 - np.sin(phi)]
    err = np.abs(err)
    f = 10000.0 ** (-np.arange(32) / 32) / (2 * np.pi)      # an example: the usual base, 64 dimensions
    whole = np.rint(f * 2.0**36).astype(np.int64)
    far = []
    for p in np.concatenate([[0, 1, (1 << 20) - 1], r.integers(0, 1 << 20, 3000)]):
        c, s = ref.angles(p, whole)
        phi = np.mod(float(p) * f, 1.0) * 2 * np.pi
        far += [np.abs(c / 4096 - np.cos(phi)).max(), np.abs(s / 4096 - np.sin(phi)).max()]
    angle = dict(largest_error=f"2**{log2(err.max())}", rms=f"2**{log2(np.sqrt((err**2).mean()))}", n=int(err.size),
                 largest_error_to_position_2_to_20=f"2**{log2(max(far))}", positions=len(far) // 2)
    return dict(silu_bf16=silu, sigmoid=sig, reciprocal_square_root=root, cosine_sine=angle)


def swiglu():
    n = 100000
    g, u = np.rint(r.normal(0, 2, (n, 16)) * 2**20).astype(np.int64), np.rint(r.normal(0, 1.5, (n, 16)) * 2**20).astype(np.int64)
    exact = g / 2**20 / (1 + np.exp(-g / 2**20)) * (u / 2**20)
    s, e, m = ref.product(ref.silu(ref.from_fixed(g, 20)), ref.from_fixed(u, 20))
    p = ref.element_value(s, e, m)
    scale, codes = ref.fp4_block(s, e, m)
    value = ref.E4M3[scale] / 512.0
    ok, ok_scale = nearest_block(p, value, codes)
    # the same from exact numbers: 53-bit products as 16-bit elements with a sticky bit
    f, ex = np.frexp(np.abs(exact))
    t = np.floor(f * 65536).astype(np.int64)
    ideal = ref.fp4_block((exact < 0).astype(int), ex - 1, t | (f * 65536 != t))
    return dict(product_before_quantising_bf16_ulp=summary(np.abs(p - exact)[exact != 0] / ulp(exact, 7)[exact != 0]),
                code_is_nearest_given_the_scale=ok, scale_is_nearest_to_a_sixth_of_the_largest=ok_scale,
                blocks_equal_to_float64=round(float(((ideal[1] == codes).all(-1) & (ideal[0] == scale)).mean()), 4),
                codes_equal_to_float64=round(float((ideal[1] == codes).mean()), 5),
                rms_error_of_a_number_relative_to_rms_of_block=round(float(np.sqrt(((ref.fp4_value(scale, codes) - exact)**2).mean() / (exact**2).mean())), 4))


def norm():
    out = {}
    freq = np.rint(10000.0 ** (-np.arange(32) / 32) / (2 * np.pi) * 2.0**36).astype(np.int64)
    for name, d, vecs, rope in (("query_head_256", 256, 4000, True), ("index_head_128", 128, 4000, True), ("layer_input_7168", 7168, 60, False)):
        x = np.rint(r.normal(0, 1, (vecs, d)) * np.exp2(r.uniform(-6, 8, (vecs, 1))) * 2**18).astype(np.int64)
        gain = ref.fp16_code(np.clip(r.normal(1, 0.25, (vecs, d)), 0.05, 4) * np.sqrt(d) * (1 if rope else 0.5))
        eps = 1e-6 * d
        exact = x / 2.0**18
        exact = exact * ref.fp16_value(gain) / np.sqrt((exact**2).sum(1, keepdims=True) + eps)
        pos = int(r.integers(0, 1 << 20))
        cos, sin = ref.angles(pos, freq)
        got8, scale, codes = ref.norm_rope(ref.from_fixed(x, 18, 12), gain, ref.deps_code(eps), False, *((cos, sin) if rope else (None, None)))
        got8 = ref.e4m3_value(got8)
        k = 64 if rope else 0
        res = {}
        if rope:
            phi = np.array([(pos * int(f)) % (1 << 36) / 2.0**36 * 2 * np.pi for f in freq])
            a, b = exact[:, 0:64:2].copy(), exact[:, 1:64:2].copy()
            exact[:, 0:64:2], exact[:, 1:64:2] = a * np.cos(phi) - b * np.sin(phi), a * np.sin(phi) + b * np.cos(phi)
            pair = np.repeat(np.hypot(a, b), 2, 1)
            err = np.abs(got8 - exact)[:, :64]
            in_range = pair < 440
            res["e4m3_rotated_ulp_of_the_pair"] = summary((err / ulp(pair, 3, -6, 8))[in_range])
            res["e4m3_rotated_ulp"] = summary((err / ulp(exact[:, :64], 3, -6, 8))[in_range], as_rounded=round(float((got8 == e4m3_nearest(exact))[:, :64].mean()), 5))
        inside = np.abs(exact[:, k:]) < 448
        res["e4m3_ulp"] = summary((np.abs(got8 - exact)[:, k:] / ulp(exact[:, k:], 3, -6, 8))[inside], as_rounded=round(float((got8 == e4m3_nearest(exact))[:, k:].mean()), 5))
        block = exact.reshape(vecs, -1, 16)
        f, ex = np.frexp(np.abs(block))
        t = np.floor(f * 65536).astype(np.int64)
        ideal = ref.fp4_block((block < 0).astype(int), ex - 1, t | (f * 65536 != t))
        res["fp4_codes_equal_to_float64"] = round(float((ideal[1] == codes).mean()), 5)
        res["fp4_scales_equal_to_float64"] = round(float((ideal[0] == scale).mean()), 5)
        out[name] = res
    return out


def norm_any_size():
    """The same for tiny and huge vectors and for uneven ones, 256 numbers each, without rotation."""
    d, n, out = 256, 2000, {}
    normal = lambda size: r.normal(0, 1, (n, d)) * np.exp2(size)
    size = lambda low, high: r.uniform(low, high, (n, 1))
    peak = normal(size(-10, 10))
    peak[np.arange(n), r.integers(0, d, n)] *= np.exp2(r.uniform(2, 16, n))
    slope = np.arange(d) / d * 30 - 15
    cases = {"bf16_from_2_to_-118_to_2_to_124": (normal(size(-118, 124)), 0), "sums_from_2_to_-16_to_2_to_30": (normal(size(-16, 30)), 0),
             "one_number_4_to_65536_times_larger": (peak, 0), "numbers_growing_2_to_30_times": (normal(slope), 0),
             "numbers_shrinking_2_to_30_times": (normal(slope[::-1]), 0), "eps_1e-6_and_numbers_of_1e-4_to_1e-2": (normal(size(-13.3, -6.6)), 1e-6)}
    for name, (x, eps) in cases.items():
        if name.startswith("bf16"):
            code = ref.from_bf16(ref.from_float(x))
            x = ref.value(code, 12)
        else:
            whole = np.clip(np.rint(x * 2.0**18), -2.0**51, 2.0**51 - 1).astype(np.int64)
            code, x = ref.from_fixed(whole, 18, 12), whole / 2.0**18
        gain = ref.fp16_code(np.clip(r.normal(1, 0.25, x.shape), 0.05, 4) * np.sqrt(d))
        length = np.sqrt((x**2).sum(1, keepdims=True) + d * eps)
        exact = np.divide(x * ref.fp16_value(gain), length, out=np.zeros_like(x), where=length > 0)
        got = ref.e4m3_value(ref.norm_rope(code, gain, ref.deps_code(d * eps))[0])
        out[name] = summary(np.abs(got - exact) / ulp(exact, 3, -6, 8), as_rounded=round(float((got == e4m3_nearest(exact)).mean()), 5))
    return out


def topk():
    n, k = 65536, 128
    v = np.rint(r.normal(0, 4, (n,)) * 2**20).astype(np.int64)
    got = ref.score16_value(ref.score16(v))
    err = np.abs(got - v / 2**20) / ulp(v / 2**20, 10, -14)
    lost = []
    for _ in range(40):
        s = np.rint(r.gumbel(0, 1.0, n) * 2**20).astype(np.int64)
        best = {b for _, b, _ in ref.topk(s[None, :, None], n - 1, 16, 0, k)}
        exact = {0} | set((1 + np.argsort(-s[1:], kind="stable")[:k - 1]).tolist())     # the first block is always in
        lost.append(len(exact - best))
    return dict(score_fp16_ulp=summary(err, as_rounded=round(float((got == (v / 2**20).astype(np.float16)).mean()), 5)),
                blocks_of_128_that_an_exact_sort_of_65536_would_choose_instead=dict(mean=round(float(np.mean(lost)), 3), largest=int(max(lost)), queries=len(lost)))


def router():
    n = 4000
    x = np.rint(r.normal(-2, 3, (n, 384)) * 2**18).astype(np.int64)
    bias = np.rint(r.normal(0, 0.05, 384) * 2**22).astype(np.int64)
    code = ref.from_fixed(x, 18, 12)
    pick, gate = ref.route(code, bias)
    s = 1 / (1 + np.exp(-x / 2.0**18))
    _, _, q = ref.gate_parts(code)
    total = s + bias / 2.0**22
    exact = np.argsort(-total, axis=1, kind="stable")[:, :4]
    same = (pick == exact).all(1)
    same_set = (np.sort(pick) == np.sort(exact)).all(1)
    sp = np.take_along_axis(s, pick, 1)
    g = sp / sp.sum(1, keepdims=True)
    return dict(sigmoid_absolute_error=f"2**{log2(np.abs(q / 2.0**24 - s).max())}", tokens=n,
                same_four_experts_as_float64=round(float(same_set.mean()), 4), same_order_too=round(float(same.mean()), 4),
                gate_bf16_ulp=summary(np.abs(ref.value(gate) - g) / ulp(g, 7)), sum_of_the_four_gates=[round(float(v), 4) for v in (ref.value(gate).sum(1).min(), ref.value(gate).sum(1).max())])


if __name__ == "__main__":
    res = dict(functions=functions(), swiglu_q4=swiglu(), norm_rope_q8=norm(), block_topk=topk(), router_top4=router())
    res["norm_rope_q8"]["any_size_e4m3_ulp"] = norm_any_size()
    OUT.mkdir(exist_ok=True)
    (OUT / "vec_accuracy.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
