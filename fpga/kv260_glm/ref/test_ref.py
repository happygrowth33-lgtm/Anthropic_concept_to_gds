#!/usr/bin/env python3
"""python3 test_ref.py [name ..]      all tests, about a minute; exit code 1 when one fails. Needs numpy only, no torch, no model."""
import contextlib
import io
import json
import sys
import tempfile
import traceback
from pathlib import Path
from types import SimpleNamespace as NS

import glm_moe_ref as G
import measure
import numpy as np
import record_layer
import synthetic as Y

VEC = G.VEC
close = lambda a, b, tol=1e-12: np.testing.assert_allclose(a, b, rtol=tol, atol=tol)


def small(seed=5, tokens=6, width=256, inner=128, count=12, rms=3.0):
    r = np.random.default_rng(seed)
    w = [[Y.weights(r, *s) for s in ((inner, width, rms), (inner, width, rms), (width, inner))] for _ in range(count)]
    return r, Y.inputs(r, tokens, width), w


def original():
    """part A against the same formulas written out number by number, from the source lines"""
    import math
    r = np.random.default_rng(1)
    D, H, E = 16, 32, 10
    x, wr, bias = 3 * r.normal(size=(3, D)), r.normal(size=(E, D)), 0.3 * r.normal(size=E)
    w = [[3 * r.normal(size=s) for s in ((H, D), (H, D), (D, H))] for _ in range(E + 1)]
    hit = 0
    def one(v, m):
        nonlocal hit
        out = [0.0] * D
        for h in range(H):
            g, u = (sum(float(m[j][h, i]) * float(v[i]) for i in range(D)) for j in (0, 1))
            hit += (g > 10) + (abs(u) > 10)
            g, u = min(g, 10.0), max(-10.0, min(10.0, u))
            a = g / (1 + math.exp(-g)) * u
            for o in range(D): out[o] += float(m[2][o, h]) * a
        return out
    got = G.block(x, wr, bias, lambda e: w[e], w[E])
    for t in range(3):
        s = [1 / (1 + math.exp(-sum(float(wr[e, i]) * float(x[t, i]) for i in range(D)))) for e in range(E)]
        best = sorted(range(E), key=lambda e: -(s[e] + bias[e]))[:8]
        total = sum(s[e] for e in best)
        y = one(x[t], w[E])
        for e in best: y = [a + 2.5 * s[e] / total * b for a, b in zip(y, one(x[t], w[e]))]
        close(got[t], y, 1e-11)
    assert hit > 50, "the limit must act in this test"
    pick, weight, _ = G.router(x, wr, bias)
    close(weight.sum(1), 2.5)


def streams():
    """norm and hyper connection: known cases, and the mixture matrix is doubly stochastic"""
    r = np.random.default_rng(2)
    s = r.normal(size=(5, 4, 32))
    post, comb, c = G.hyper(s, np.zeros((24, 128)), np.zeros(24), np.ones(3))
    close(post, np.ones((5, 4))); close(comb, np.full((5, 4, 4), 0.25), 1e-5); close(c, (0.5 + 1e-6) * s.sum(1))
    fn, base, scale = 0.1 * r.normal(size=(24, 128)), r.normal(size=24), r.normal(size=3)
    post, comb, c = G.hyper(s, fn, base, scale)
    close(comb.sum(1), np.ones((5, 4)), 1e-4); close(comb.sum(2), np.ones((5, 4)), 1e-3)
    i = 3                                                               # one token by hand: pre = first four, post = next four
    flat = s[i].ravel() / np.sqrt((s[i]**2).mean() + 1e-5)
    v = fn @ flat
    close(c[i], sum((1 / (1 + np.exp(-(v[k] * scale[0] + base[k]))) + 1e-6) * s[i, k] for k in range(4)))
    close(post[i], [2 / (1 + np.exp(-(v[4 + k] * scale[1] + base[4 + k]))) for k in range(4)])
    m = np.array([[np.exp(v[8 + 4 * a + b] * scale[2] + base[8 + 4 * a + b]) for b in range(4)] for a in range(4)])
    m = m / m.sum(1, keepdims=True)                                     # softmax over the new streams, then 20 times columns first
    for k in range(20):
        if k: m = m / m.sum(1, keepdims=True)
        m = m / m.sum(0, keepdims=True)
    close(comb[i], m, 1e-4)
    y = r.normal(size=(5, 32))
    close(G.expand(s, post, comb, y)[i, 1], post[i, 1] * y[i] + sum(comb[i, k, 1] * s[i, k] for k in range(4)))
    x = G.rms_norm(3 * y, np.full(32, 2.0))
    close((x**2).mean(1), 4 * np.ones(5), 1e-4)


def formats():
    """decoders: every code by hand, the order of the nibbles, blocks of scales; and our 4-bit rule against a search over all scales and codes"""
    e4 = lambda c: (-1)**(c >> 7) * ((c & 7) / 8 * 2.0**-6 if not c >> 3 & 15 else (1 + (c & 7) / 8) * 2.0**((c >> 3 & 15) - 7))
    c = np.array([k for k in range(256) if k & 127 != 127] + [0, 1], np.uint8).reshape(2, 128)
    close(G.fp8_values(c, [[2.0, 0.5], [3.0, 1.0]]), [[e4(int(v)) * ((2, .5), (3, 1))[i][j // 64] for j, v in enumerate(row)] for i, row in enumerate(c)])
    try: G.fp8_values(np.full((2, 2), 127, np.uint8), 1.0)
    except AssertionError: pass
    else: raise AssertionError("NaN went through")
    assert G.nvfp4_codes(np.array([[0x21, 0xF3]], np.uint8)).tolist() == [[1, 2, 3, 15]]
    close(G.fp4_values(np.arange(16)[None], np.array([[0x38]]), 0.25)[0], [.25 * v for v in (0, .5, 1, 1.5, 2, 3, 4, 6, 0, -.5, -1, -1.5, -2, -3, -4, -6)])
    r = np.random.default_rng(3)
    x = r.standard_t(4, (64, 64)) * np.exp(r.normal(size=(64, 1)))
    q = G.to_fp4(x, 3)
    got, b = G.fp4_values(*q, 2.0**-3), x.reshape(64, 4, 16) * 8
    scales = np.array([e4(k) for k in range(1, 127)])
    s = scales[np.abs(scales * 6 - np.abs(b).max(-1)[..., None]).argmin(-1)][..., None]
    close(VEC.e4m3_value(q.scale.astype(int))[..., None], s)
    grid = np.array([0, .5, 1, 1.5, 2, 3, 4, 6])
    assert (np.abs(got.reshape(b.shape) * 8 - b) <= np.abs(np.abs(b)[..., None] - s[..., None] * grid).min(-1) + 1e-12).all(), "a code is not the nearest one"
    w = Y.weights(r, 128, 256)
    g = Y.nvfp4_global(w)
    packed, scale = Y.to_nvfp4(w, g)
    assert G.error(G.fp4_values(G.nvfp4_codes(packed), scale, 1 / g), w) < 0.12
    f = np.arange(1, 127)
    ratio = VEC.e4m3_value(G.refit(f, 0.7).astype(int)) / VEC.e4m3_value(f)
    assert abs(ratio[f > 24] / 0.7 - 1).max() <= 1 / 16 + 1e-9, "a moved scale is further away than half a step"


def through_engine_reference(xq, pick, gate, w, p):
    """the same sums from eng_layer() of tools/soc/soc_ref.py, the play of the engine that the benches use; weights handed over where it keeps decoded experts"""
    n, D = len(pick), xq.code.shape[1]
    put, hid = {}, D // 128
    code = lambda m: (m.code.astype(np.int64), m.scale.astype(np.int64))
    act, sc = np.zeros((n * 64, 128), np.uint8), np.zeros((n * 64, 8), np.uint8)
    for t in range(n): act[t * 64:t * 64 + hid], sc[t * 64:t * 64 + hid] = xq.code[t].reshape(hid, -1), xq.scale[t].reshape(hid, -1)
    consts = dict(exp=p.i & 63 | (p.o & 63) << 6 | (p.d & 63) << 12, nf=len(w), nr=0)
    s = NS(z=NS(H=1, nch=0, cut=lambda T: (0, 0, T)), t=NS(consts=consts, per_stack=len(w), D=D), log=NS(act=[]), step=0, no=0, trace=False,
           weights={(0, 0, 0, e): [code(m) for m in v] for e, v in enumerate(w)}, put=lambda d, h, at, b: put.__setitem__(at, np.array(b)))
    cho = [(t, k, int(pick[t, k]), int(gate[t, k]), t == n - 1 and k == pick.shape[1] - 1) for t in range(n) for k in range(pick.shape[1])]
    G.S.Play.eng_layer(s, NS(d=0, h=0, id=0, cho=cho, act=act, scale=sc), dict(lasts=1, page=0, res=0, abase=0, sbase=0, sstep=1, kstep=0))
    return np.stack([put[t].view("<u2") for t in range(n)])


def beyond(x, pick, get, d):
    """how many gate and up sums lie beyond the limit, from the decoded numbers, token by token. d: factor of the gate and up weights. (gate, up > 10, up < -10, all)"""
    n = np.zeros(4, int)
    for v, row in zip(x, pick):
        for e in row:
            g, u = (m @ v for m in (G.fp4_values(*m, d) for m in get(e)[:2]))
            n += [sum(g > 10), sum(u > 10), sum(u < -10), len(g)]
    return n


def _engine(tokens, width, inner, count, k):
    r, x, w = small(7, tokens, width, inner, count)
    shifts = [G.shift_for(max(np.abs(m).max() for v in w for m in part(v))) for part in (lambda v: v[:2], lambda v: v[2:])]
    q, p = [[G.to_fp4(m, shifts[j == 2]) for j, m in enumerate(v)] for v in w], G.points(*shifts, 2)
    pick = np.stack([r.permutation(count)[:k] for _ in range(tokens)])
    gate, xq = G.gate_words(r.uniform(0.05, 0.9, (tokens, k))), G.to_fp4(x)
    seen = {}
    sums = G.ours(xq, pick, gate, lambda e: q[e], p, seen=seen)
    assert (G.S.to_bf16(sums.view(np.float32)) == through_engine_reference(xq, pick, gate, q, p)).all(), "ours() and eng_layer() differ"
    n = beyond(G.fp4_values(*xq), pick, lambda e: q[e], 2.0**p.i)
    assert (seen["gate"], seen["up"], seen["numbers"]) == (n[0], n[1] + n[2], n[3]), f"sums beyond the limit: counted {seen}, right is {n}"
    return n


def engine():
    """ours() is bit for bit what eng_layer() of soc_ref.py computes; small, and two experts at the true size 4,096 x 2,048"""
    assert (_engine(12, 256, 128, 12, 8) > 0).all(), "every kind of sum beyond the limit must occur in this test"
    _engine(1, 4096, 2048, 2, 2)


def limit():
    """the limit in B: without effect where nothing exceeds 10, right where it acts, and the same before and after rounding"""
    r, x, w = small(9, 8, rms=5.0)
    steps = lambda x4, q, p, on: measure.expert(x4, q, ("sums", "a4", *on), p)
    shifts = [G.shift_for(max(np.abs(m).max() for v in w[:1] for m in part(v))) for part in (lambda v: v[:2], lambda v: v[2:])]
    p, q = G.points(*shifts, 2), [G.to_fp4(m, shifts[j == 2]) for j, m in enumerate(w[0])]
    xq, one, none = G.to_fp4(x), np.full((8, 1), 0x3F80), np.zeros((8, 1), int)
    v = [G.fp4_values(*m, 2.0**-shifts[j == 2]) for j, m in enumerate(q)]
    for lim, on in ((None, ("no limit",)), (10.0, ())):
        got = G.fp32(G.ours(xq, none, one, lambda e: q, p, lim))
        close(got, Y.bf16(steps(G.fp4_values(*xq), v, p, on)), 1e-9)    # a second way in float64: limits after the rounding in one, before it in the other
    today = G.ours(xq, none, one, lambda e: q, p)
    assert (today != G.ours(xq, none, one, lambda e: q, p, 10.0)).any() and (today == G.ours(xq, none, one, lambda e: q, p, 1e4)).all()


def unit():
    """norm unit and router as the circuits do them stay close to the original"""
    res = measure.routing(64, 1024)
    assert res["x of our norm unit, E4M3"] < 0.04 and res["weights, tokens with the same choice"] < 0.01 and res["choices that differ"] < 0.1, res
    r = np.random.default_rng(4)                                        # a small stream: the 1e-5 in the root counts as much as the squares
    c = Y.bf16(r.normal(size=(4, 1024)) * np.sqrt(1e-5))
    assert G.error(VEC.e4m3_value(G.our_norm(c, np.ones(1024))[0]), G.rms_norm(c, 1.0)) < 0.04, "the small number in the root is missing or wrong"


class Part:
    """stand-in for a torch module: forward hooks and a call"""
    def __init__(self, f): self.f, self.hooks = f, []

    def register_forward_hook(self, h):
        self.hooks.append(h)
        return NS(remove=lambda: self.hooks.remove(h))

    def __call__(self, *a):
        out = self.f(*a)
        for h in list(self.hooks): h(self, a, out)
        return out


def command(d, kind, file, *more):
    """glm_moe_ref.py as from the shell: (exit code, what it printed)"""
    sys.argv = ["ref", str(d / f"{file}.npz"), "--weights", str(d / kind), *more]
    text = io.StringIO()
    with contextlib.redirect_stdout(text):
        try: G.main()
        except SystemExit as e: code = int(e.code)
    return code, text.getvalue()


def board_test():
    """the whole way: checkpoint files of both published formats, a stand-in of the original model under record_layer.py, comparison, sums of a board"""
    r, _, w = small(11, count=14, rms=4.0)
    D, L, T, f32 = 256, 3, 6, lambda a: a.astype(np.float32)
    shared, gain = [Y.weights(r, *m.shape, 2.0) for m in w[0]], np.exp(0.3 * r.normal(size=D))
    wr, bias = Y.weights(r, 14, D, 1.5), 0.05 * r.normal(size=14)
    hc = 0.05 * r.normal(size=(24, 4 * D)), r.normal(size=24), np.ones(3)
    fp8, nv = {}, {}
    name = lambda e, j: f"model.language_model.layers.{L}.mlp.experts.{e}.{('gate_proj', 'up_proj', 'down_proj')[j]}."
    for e, v in enumerate(w):
        for j, m in enumerate(v):
            code, s = Y.to_fp8(m)
            fp8[name(e, j) + "weight"], fp8[name(e, j) + "weight_scale_inv"] = ("F8_E4M3", code), ("F32", s)
            v[j] = G.fp8_values(code, s)
        g = [Y.nvfp4_global(v[0], v[1])] * 2 + [Y.nvfp4_global(v[2])]
        for j, m in enumerate(v):
            packed, s = Y.to_nvfp4(m, g[j])
            for k, a in (("packed", ("U8", packed.astype(np.uint8))), ("scale", ("F8_E4M3", s)), ("global_scale", ("F32", np.array([g[j]], np.float32)))): nv[name(e, j) + "weight_" + k] = a
    # the layer as the model runs it, with the module names and the order of results of the source
    gate = Part(lambda x: (lambda p, v, l: (l, v, p))(*G.router(x.reshape(-1, D), wr, bias)))
    ex, sh = Part(lambda x, p, v: f32(G.experts(x, p, v, lambda e: w[e]))), Part(lambda x: f32(G.mlp(x, *shared)))
    def moe(x):
        _, v, p = mlp.gate(x)
        return mlp.experts(x[0], p, v)[None] + mlp.shared_experts(x)
    mlp = Part(moe); mlp.gate, mlp.experts, mlp.shared_experts = gate, ex, sh
    layer = NS(mlp=mlp, ffn_hc=Part(lambda s: tuple(a[None] for a in G.hyper(s[0], *hc))))
    after = []
    def run():
        post, comb, c = layer.ffn_hc(f32(r.normal(size=(1, T, 4, D))))
        mlp(Y.bf16(G.rms_norm(c, gain)))
        after.append(1)
    got = record_layer.collect(layer, run)
    assert not after and not mlp.hooks, "the run was not stopped after the block, or hooks stayed"
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        record_layer.save(d / "rec.npz", got, model="stand-in", layer=L)
        rec = G.read_record(d / "rec.npz")
        assert rec["streams"].shape == (T, 4, D) and rec["comb"].shape == (T, 4, 4) and rec["meta"]["layer"] == L
        post, comb, c = G.hyper(rec["streams"].astype(float), *hc)      # the chain from the streams to x closes
        close(rec["collapsed"], c, 1e-6); assert G.error(rec["x"], G.rms_norm(c, gain)) < 0.005
        for kind, t, most in (("fp8", fp8, 1e-6), ("nv", nv, 0.2)):
            (d / kind).mkdir(); Y.write_safetensors(d / kind / "a.safetensors", t)
            ck = G.Checkpoint(d / kind)
            load = lambda: G.Loaded(ck, L, np.unique(rec["pick"]))
            res, out = G.compare(rec, load(), say=lambda *_: None)
            assert res["A: recorded routed part"] < most, res
            assert 0.05 < res["B limit: recorded routed part"] < res["B today: recorded routed part"] < 0.5 and res["sums beyond the limit, gate"] > 1e-4, res
            assert res["B limit + recorded shared expert: recorded block"] < res["B limit: recorded routed part"]
            assert res["B limit: 4-bit formats alone"] < 0.05, res
            q, xq = load(), G.fp4_values(out["x_code"], out["x_scale"])
            n = beyond(xq, rec["pick"], q.fp4, 2.0**-q.shifts[0])
            assert (n > 0).all() and (res["sums beyond the limit, gate"], res["sums beyond the limit, up"]) == (n[0] / n[3], (n[1] + n[2]) / n[3]), (res, n)
            hw = {"sum": out["sum_limit"].copy(), "which": "limit"}
            assert G.compare(rec, load(), hw, lambda *_: None)[0]["wrong sums of the board"] == 0
            hw["sum"][2, 77] ^= 1                                       # one wrong bit of a board must be found
            assert G.compare(rec, load(), hw, lambda *_: None)[0]["wrong sums of the board"] == 1
            np.savez(d / "bad.npz", **hw); hw["sum"][2, 77] ^= 1; np.savez(d / "good.npz", **hw)
            record_layer.save(d / "off.npz", {**got, "routed": got["routed"] * 1.03}, model="stand-in, sums 3 % too large", layer=L)
            for file, board, code in (("rec", "good", 0), ("rec", "bad", 1), ("off", "good", int(kind == "fp8"))):
                assert command(d, kind, file, "--hw", str(d / f"{board}.npz"), "--expect", str(d / "out.npz"))[0] == code, (kind, file, board)
            code, text = command(d, kind, "rec")
            assert code == 3 and "INCOMPLETE" in text, "without the sums of a board the test is not complete"
            np.savez(d / "h.npz", sum=out["sum_today"], points=out["points"]); assert command(d, kind, "rec", "--hw", str(d / "h.npz"))[0] == 0    # `which` left out: today
            np.savez(d / "h.npz", sum=out["sum_today"], which="limit"); assert command(d, kind, "rec", "--hw", str(d / "h.npz"))[0] == 1
            np.savez(d / "h.npz", sum=out["sum_today"], points=out["points"] + 1)
            try: command(d, kind, "rec", "--hw", str(d / "h.npz"))
            except AssertionError as e: assert "binary points" in str(e)
            else: raise AssertionError("sums made with other binary points were accepted")
            s = out["shifts"]
            code, text = command(d, kind, "rec", "--shifts", f"{s[0] + 5},{s[1]}"); assert code == 1 and "cut off" in text, text
            code, text = command(d, kind, "rec", "--exp-o", str(out["points"][1] + 3)); assert code == 1 and "cut off" in text, text
            assert command(d, kind, "rec", "--expect", str(d / "out.npz"))[0] == 3
            z = np.load(d / "out.npz", allow_pickle=False)
            assert (z["sum_today"] == out["sum_today"]).all() and len(json.loads(str(z["experts"]))) == len(np.unique(rec["pick"]))
        part = lambda k, a, b: k.replace(a + "_proj", "_").replace(b + "_proj", a + "_proj").replace("._.", f".{b}_proj.")
        for what, t in (("codes of every byte swapped", {k: (a, v >> 4 | v << 4) if k.endswith("_packed") else (a, v) for k, (a, v) in nv.items()}),
                        ("gate and up exchanged", {part(k, "gate", "up"): v for k, v in nv.items()}),
                        ("gate and up exchanged in one expert", {part(k, "gate", "up") if f".{rec['pick'][0, 0]}.g" in k or f".{rec['pick'][0, 0]}.u" in k else k: v for k, v in nv.items()})):
            bad = Path(tempfile.mkdtemp(dir=d)); Y.write_safetensors(bad / "a.safetensors", t)
            assert set(t) == set(nv)
            command(d, bad.name, "rec", "--expect", str(d / "out.npz"))  # a perfect board that reads the same wrong weights
            z = np.load(d / "out.npz"); np.savez(d / "h.npz", sum=z["sum_today"], which="today")
            code, text = command(d, bad.name, "rec", "--hw", str(d / "h.npz"))
            assert code == 1 and "PASS  every sum of the board" in text, f"{what}: exit code {code}\n{text}"
            assert "one expert" in what or "FAIL  the 4-bit weights give the recorded result" in text, f"{what}: the error itself is not judged\n{text}"


def binary_points():
    """shifts and exp_o: as large as fits, from all matrices; what does not fit is refused; small sums lose nothing"""
    r, x, w = small(17, 4, count=8, rms=1.0)
    for j, much in ((1, 9.0), (0, 9.0)):                                # once the up, once the gate matrices are the larger ones
        v = [[m * (much if k == j else 1) for k, m in enumerate(e)] for e in w]
        ck = NS(expert=lambda layer, e, parts=(0, 1, 2): [("values", v[e][k]) for k in range(len(parts))])
        got = G.Loaded(ck, 0, range(8)).shifts
        right = [max(s for s in range(-30, 30) if max(np.abs(m).max() for e in v for m in part(e)) * 2.0**s <= 2688) for part in (lambda e: e[:2], lambda e: e[2:])]
        assert list(got) == right, f"shifts {got}, right is {right}"
        for s in ((right[0] + 2, right[1]), (right[0], right[1] + 2)):
            try: [G.Loaded(ck, 0, [], s).fp4(e) for e in range(8)]
            except G.TooLarge: pass
            else: raise AssertionError(f"weights that do not fit with the shifts {s} were accepted")
    G.to_fp4(np.full((1, 16), 2688.0)); G.refit(np.array([120]), 448 / 256)
    try: G.refit(np.array([120]), 2.0)                                  # code 120 is 256: 512 does not fit
    except G.TooLarge: pass
    else: raise AssertionError("a moved scale above 448 was accepted")
    errors = []
    pick, weight = np.stack([r.permutation(8) for _ in range(4)]), r.uniform(0.1, 0.5, (4, 8))
    for size in (1.0, 0.02):                                            # the same experts with gate and up 50 times smaller
        v = [[e[0] * size, e[1] * size, e[2]] for e in w]
        sg, sd = (G.shift_for(max(np.abs(m).max() for e in v for m in part(e))) for part in (lambda e: e[:2], lambda e: e[2:]))
        q, xq = [[G.to_fp4(m, (sg, sg, sd)[j]) for j, m in enumerate(e)] for e in v], G.to_fp4(x)
        x4, top = G.fp4_values(*xq), 0
        for t in range(4):                                              # the largest product, token by token
            for e in range(8):
                g, u = (G.fp4_values(*m, 2.0**-sg) @ x4[t] for m in q[e][:2])
                top = max(top, max(abs(a / (1 + np.exp(-a)) * b) for a, b in zip(g, u)))
        close(G.largest_product(xq, pick, lambda e: q[e], sg), top)
        o = G.exp_o_for(top, sd)
        assert 2688 / 8 < top * 2.0**o <= 2688 / 4, f"exp_o = {o} for products up to {top}"
        errors.append(G.error(G.final(G.ours(xq, pick, G.gate_words(weight), lambda e: q[e], G.points(sg, sd, o))), G.experts(x, pick, weight, lambda e: v[e])))
    assert errors[1] < errors[0] + 0.01, f"error {errors[0]:.3f} with sums of size 1, {errors[1]:.3f} with sums of size 0.02"
    for top, sd in ((1e-9, 20), (1e9, 20), (1.0, -28), (1e-9, 31), (0, 5)): G.points(0, sd, G.exp_o_for(top, sd))     # always six bits


def conditions():
    """every bound of verdict() by itself, the exit codes, and one wrong expert among eight"""
    good = {"A: recorded routed part": 0.0099, "4-bit formats alone: recorded routed part": 0.399, "  distance from 1 beyond 4 standard errors": 0.249,
            "B limit: 4-bit formats alone": 0.039, "wrong sums of the board": 0}
    assert G.exit_code(G.verdict(good, True)) == 0
    for k, v in (("A: recorded routed part", 0.0101), ("4-bit formats alone: recorded routed part", 0.401), ("  distance from 1 beyond 4 standard errors", 0.251),
                 ("B limit: 4-bit formats alone", 0.041), ("wrong sums of the board", 1)):
        for v in (v, float("nan")): assert G.exit_code(G.verdict({**good, k: v}, True)) == 1, k
    del good["wrong sums of the board"]
    assert G.exit_code(G.verdict(good, False)) == 3 and G.exit_code(G.verdict({**good, "B limit: 4-bit formats alone": 1}, False)) == 1
    r, x, w = small(19, 6, count=8, rms=1.5)
    pick, weight = np.stack([r.permutation(8) for _ in range(6)]), r.uniform(0.2, 0.5, (6, 8))
    want = G.experts(x, pick, weight, lambda e: w[e])
    sg, sd = (G.shift_for(max(np.abs(m).max() for e in w for m in part(e))) for part in (lambda e: e[:2], lambda e: e[2:]))
    q = [[G.to_fp4(m, (sg, sg, sd)[j]) for j, m in enumerate(e)] for e in w]
    for wrong in (None, [q[3][1], q[3][0], q[3][2]], [q[3][0], q[3][1], q[4][2]]):    # right; gate and up exchanged in expert 3; its down matrix from expert 4
        names, f, sigma = G.expert_factors(pick, G.formats_alone(x, pick, weight, lambda e: wrong if wrong and e == 3 else q[e], G.points(sg, sd, 3)), want)
        far = np.abs(f - 1) - 4 * sigma > 0.25
        assert far.tolist() == [wrong is not None and e == 3 for e in names], f


def bf16_sum():
    """the sum of the experts as the original makes it in BF16: 1 + 1/128 times 1.01 becomes 1.015625, and 4 + 1.015625 becomes 5; with exact products it is 5.03125"""
    close(measure.add_bf16(np.array([4.0]), np.array([1 + 1 / 128]), 1.01), [5.0])


def nvfp4_gates():
    """global scales of the down matrices, different for every expert and no powers of two, end up in the gate words"""
    r, x, w = small(13, 4, count=8, rms=1.0)
    w = [[m * (1 + 0.37 * e) for m in v] for e, v in enumerate(w)]
    pick, weight = np.tile(np.arange(8), (4, 1)), r.uniform(0.1, 0.5, (4, 8))
    want = G.experts(x, pick, weight, lambda e: w[e], 1e9)
    sg, sd = G.shift_for(max(np.abs(m).max() for v in w for m in v[:2])), G.shift_for(max(np.abs(v[2]).max() for v in w))
    fac, q = np.zeros(8), []
    for e, v in enumerate(w):
        g, gd = Y.nvfp4_global(*v[:2]), Y.nvfp4_global(v[2])
        n = [Y.to_nvfp4(m, k) for m, k in zip(v, (g, g, gd))]
        q.append([G.Fp4(G.nvfp4_codes(a), G.refit(s, 2.0**sg / g) if j < 2 else s) for j, (a, s) in enumerate(n)]); fac[e] = 2.0**sd / gd
    y = G.final(G.ours(G.to_fp4(x), pick, G.gate_words(weight, fac[pick]), lambda e: q[e], G.points(sg, sd, 2)))
    assert G.error(y, want) < 0.3, G.error(y, want)


TESTS = [original, streams, formats, engine, limit, unit, binary_points, conditions, bf16_sum, nvfp4_gates, board_test]


def main():
    bad = 0
    for t in TESTS:
        if sys.argv[1:] and t.__name__ not in sys.argv[1:]: continue
        argv = list(sys.argv)
        try: t(); print("ok   ", t.__name__, flush=True)
        except Exception:
            bad += 1; traceback.print_exc(); print("WRONG", t.__name__, flush=True)
        sys.argv = argv
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
