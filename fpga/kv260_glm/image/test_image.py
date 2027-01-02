#!/usr/bin/env python3
"""Tests of the image tools against the models of the repository: python3 test_image.py [name ..]. About a minute. test_rtl.py does the same against the circuits."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ckimage       # noqa: E402
import fp4           # noqa: E402
import glm_names     # noqa: E402
import mkimage       # noqa: E402
import pages         # noqa: E402
import repo          # noqa: E402
import st_read       # noqa: E402
import testdata      # noqa: E402

WORK = None


def run(tool, *args):
    """(exit code, all it says)"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = tool.main([str(a) for a in args])
    return code, out.getvalue()


def must(tool, *args):
    code, text = run(tool, *args)
    assert code == 0, f"{args}\n{text}"
    return text


def raises(kind, f, *args, **kw):
    try:
        f(*args, **kw)
    except kind as e:
        return str(e)
    raise AssertionError(f"no {kind.__name__}")


def soc_ref():
    sys.path.insert(0, str(repo.ROOT / "tools/soc"))
    import mktable
    import soc_ref
    return mktable, soc_ref


def bench(lay, w, k, build):
    """A table and the flash of the benches for the same weights: soc_ref.put_flash on the data that the source must give."""
    mktable, ref = soc_ref()
    z = NS(nch=lay.nch, H=lay.stacks, D=1)
    t = NS(moe=dict(input=lay.hidden, width=lay.width, weight="fp4_16"), z=z, run={}, per_stack=lay.per_stack, kinds=lay.layers)
    mktable.Maker.experts(t)                                    # the sizes by the function that the step tables use
    t.die, t.consts = z, dict(nf=lay.per_stack, nr=0)
    data = {c: [[w[l, e][j] for e in range(lay.experts)] for l in lay.layers] for j, c in enumerate("gud")}
    mem = NS(half={(0, h): None for h in range(lay.stacks)}, flash={})
    ref.put_flash(t, mem, data)
    return ref, t, mem


# ------------------------------------------------------------------------------------------------ the tests
def test_reader():
    """safetensors: what is written comes back, whole and in parts; damaged files and unknown dtypes are refused"""
    r, f = np.random.default_rng(0), WORK / "a.safetensors"
    a, b, c = r.normal(size=(5, 7, 3)).astype("<f4"), r.integers(0, 256, (6, 4), np.uint8), np.array([1.5], "<f4")
    t = {"x": ("F32", a.shape, a), "y": ("F8_E4M3", b.shape, b), "z": ("F32", (1,), c), "none": ("BF16", (0, 4), np.zeros((0, 4), "<u2"))}
    st_read.write(f, t, {"format": "pt"})
    s = st_read.File(f)
    assert (s.read("x") == a).all() and (s.read("x", 3) == a[3]).all() and (s.read("x", 2, (1, 5)) == a[2, 1:5]).all() and (s.read("y", (2, 6)) == b[2:]).all()
    assert s.read("none").shape == (0, 4) and s.metadata == {"format": "pt"}
    raises(IndexError, s.read, "x", 5)
    raises(IndexError, s.read, "x", (0, 6))
    raw = f.read_bytes()
    n = int.from_bytes(raw[:8], "little")
    head = raw[8:8 + n]

    def broken(data):
        (WORK / "b.safetensors").write_bytes(data)
        return raises(st_read.FormatError, st_read.File, WORK / "b.safetensors")
    broken(raw[:5])
    assert "download" in broken(raw[:-1])
    broken(raw + b"x")
    broken((1 << 40).to_bytes(8, "little") + raw[8:])
    assert "unknown dtype" in broken(raw[:8] + head.replace(b'"F8_E4M3"', b'"F8_E4M9"') + raw[8 + n:])
    broken(raw[:8] + head.replace(b"[5,7,3]", b"[5,7,4]") + raw[8 + n:])
    broken(raw[:8] + head.replace(b'"y"', b'"x"') + raw[8 + n:])
    st_read.write(f, {"q": ("F4", (2, 4), np.zeros(4, np.uint8))})
    raises(st_read.FormatError, st_read.File(f).read, "q")
    # values of the 8-bit floats: by the definition, one after the other
    for code in range(256):
        e, m = code >> 3 & 15, code & 7
        v = float("nan") if code & 127 == 127 else (-1) ** (code >> 7) * (m / 8 * 2.0**-6 if e == 0 else (1 + m / 8) * 2.0 ** (e - 7))
        assert np.array_equal(st_read.to_float(np.array([code], np.uint8), "F8_E4M3"), np.array([v], np.float32), equal_nan=True), code
    # all 65,536 numbers of BF16: sign, 8 bits of exponent, 7 bits behind the point (tool and checker share to_float, so only this looks at it)
    u = np.arange(65536)
    e, m = u >> 7 & 255, u & 127
    v = np.where(e == 0, m * 2.0**-133, (128 + m) * np.exp2(e - 134.0))
    v = np.where(e == 255, np.where(m, np.nan, np.inf), v) * np.where(u >> 15, -1, 1)
    with np.errstate(invalid="ignore"):
        got = st_read.to_float(u.astype("<u2"), "BF16").astype(np.float64)
    assert np.array_equal(got, v, equal_nan=True) and (np.signbit(got) == (u >> 15 > 0))[e < 255].all()
    # an index that does not fit to its files: it names another file, it names a tensor that is not there, one tensor stands in two files
    for n, why in enumerate(("the index says", "should stand in", "stands in")):
        x = lambda name: {name: ("U8", (2,), np.zeros(2, np.uint8))}
        st_read.write_checkpoint(WORK / f"i{n}", [x("a") | x("a2"), x("b"), x("a" if n == 2 else "c")])
        i = WORK / f"i{n}/model.safetensors.index.json"
        d = json.loads(i.read_text())
        if n == 0:
            d["weight_map"]["a"] = d["weight_map"]["b"]
            os.unlink(WORK / "i0/model-00002-of-00003.safetensors")     # only the file that holds a tells
        if n == 1:
            d["weight_map"]["d"] = d["weight_map"]["c"]
        i.write_text(json.dumps(d))
        assert why in raises(st_read.FormatError, st_read.Checkpoint, WORK / f"i{n}"), why


def test_names():
    """every name of the real model is known in all three builds; one wrong name, shape or parameter stops everything"""
    m = glm_names.Model()
    c = m.c
    assert c.n_routed_experts == 288 and len(m.expert_layers) == 42 and sum(m.linear) == 34 and [i for i in range(45) if not m.linear[i]] == list(range(3, 45, 4))
    n = 0
    for l in range(46):
        for at in ("model.language_model.layers", "model.layers"):
            for p, (kind, shape) in m.layer(l).items():
                o = glm_names.classify(m, f"{at}.{l}.{p}")
                assert (o.kind, o.shape, o.layer) == (kind, shape, l)
                n += int(np.prod(shape)) if at == "model.layers" else 0
    o = glm_names.classify(m, "model.language_model.layers.44.mlp.experts.287.down_proj.weight_scale")
    assert (o.kind, o.layer, o.expert, o.matrix, o.param, o.shape) == ("expert", 44, 287, "down", "weight_scale", (4096, 128))
    weights = n + 43 * 288 * 3 * 4096 * 2048 + 2 * 154880 * 4096
    assert abs(weights / 1e9 - 320.8) < 0.1, weights             # the published total: 320 or 321 billion
    for bad in ("model.language_model.layers.3.mlp.experts.288.up_proj.weight", "model.language_model.layers.2.mlp.experts.0.up_proj.weight",
                "model.language_model.layers.3.mlp.experts.0.up_proj.weight_scale_2", "model.language_model.layers.46.input_layernorm.weight",
                "model.language_model.layers.3.self_attn.q_proj.weight", "model.language_model.layers.4.self_attn.q_a_proj.weight", "embed_tokens.weight",
                "model.lm_head.weight", "model.visual.blocks.0.attn.q_proj.weight", "model.language_model.layers.3.mlp.experts.0.gate.weight",
                "model.language_model.layers.3.input_layernorm.weight_scale_inv", "model.language_model.layers.45.hc_attn_fn", ""):
        raises(glm_names.UnknownTensor, glm_names.classify, m, bad)
    for good, kind in (("model.language_model.layers.4.self_attn.forget_gate.A_log", "attention_linear"), ("model.language_model.layers.4.attn_hc.fn", "hyper"),
                       ("model.language_model.layers.7.self_attn.indexer.selector.weights_proj.weight", "index"), ("lm_head.weight", "head"),
                       ("model.language_model.layers.3.mlp.shared_experts.up_proj.weight_scale_inv", "shared_expert"),
                       ("model.language_model.layers.3.mlp.experts.gate_up_proj", "expert_fused")):
        assert glm_names.classify(m, good).kind == kind
    for build in ("nvfp4", "fp8", "float"):
        testdata.checkpoint(WORK / build, build)
        x = glm_names.Map(st_read.Checkpoint(WORK / build))
        good, text = glm_names.report(x)
        assert good, text
    cases = dict(extra=lambda a: a.__setitem__("model.language_model.layers.3.mlp.experts.1.up_proj.weight_shape", ("F32", (1,), np.zeros(1, "<f4"))),
                 shape=lambda a: a.__setitem__("lm_head.weight", ("BF16", (64, 255), np.zeros((64, 255), "<u2"))),
                 dtype=lambda a: a.__setitem__("model.language_model.layers.3.mlp.experts.1.up_proj.weight_scale", ("F8_E5M2", (128, 16), np.zeros((128, 16), "u1"))),
                 gone=lambda a: a.pop("model.language_model.layers.3.mlp.experts.1.up_proj.weight_global_scale"))
    for name, change in cases.items():
        testdata.checkpoint(WORK / f"bad_{name}", change=change)
        p = subprocess.run([sys.executable, HERE / "glm_names.py", WORK / f"bad_{name}"], capture_output=True, text=True)
        assert p.returncode == 1 and "NOT UNDERSTOOD" in p.stdout, p.stdout + p.stderr
        code, text = run(mkimage, "make", WORK / f"bad_{name}", WORK / f"bad_{name}.img")
        assert code == 1 and not (WORK / f"bad_{name}.img").exists() and ("experts.1.up_proj" in text or "lm_head" in text or "expert 1 up" in text), text
    # shapes and number types that a run would only meet later, or never: the listing and mkimage.py have to refuse them before anything is written
    at = "model.language_model.layers.3."
    up = f"{at}mlp.experts.1.up_proj.weight"

    def put(name, dtype=None, shape=None):
        def change(a):
            d, s, _ = a[name]
            d, s = dtype or d, shape or s
            a[name] = (d, s, np.zeros(s, st_read.DTYPES[d][1]))
        return change

    def copy(old, new):
        return lambda a: a.__setitem__(new, a[old])
    for build, name, change in (("nvfp4", up, put(f"{up}_scale", shape=(128, 16, 1))), ("nvfp4", up, put(f"{up}_packed", shape=(1, 128, 128))),
                                ("nvfp4", "input_global_scale", put(f"{at}mlp.experts.1.up_proj.input_global_scale", "I32")), ("fp8", up, put(f"{up}_scale_inv", "F16")),
                                ("fp8", up, put(f"{up}_scale_inv", "U32")), ("float", up, put(up, "I16")), ("nvfp4", "mlp.gate.weight", put(f"{at}mlp.gate.weight", "I16")),
                                ("nvfp4", "mlp.gate.weight", put(f"{at}mlp.gate.weight", "F8_E4M3")), ("nvfp4", "mlp.gate.weight", put(f"{at}mlp.gate.weight", shape=(8, 1, 256))),
                                ("nvfp4", "visual.downsample", put("model.visual.downsample.weight", shape=(12, 8, 2, 1))),
                                ("nvfp4", "visual.blocks.0", put("model.visual.blocks.0.attn.q_norm.weight", "U8")),
                                ("float", "the same as", copy(up, up.replace("language_model.", ""))),
                                ("nvfp4", "the same as", copy(f"{at}mlp.gate.weight", "model.layers.3.mlp.gate.weight")),
                                ("nvfp4", "the same as", copy("model.language_model.norm.weight", "model.norm.weight")),
                                ("nvfp4", "no weight to it", lambda a: (a.__setitem__(f"{at}mlp.shared_experts.up_proj.weight_scale_inv", ("F32", (1, 2), np.zeros((1, 2), "<f4"))),
                                                                       a.pop(f"{at}mlp.shared_experts.up_proj.weight")))):
        shutil.rmtree(WORK / "odd", ignore_errors=True)
        testdata.checkpoint(WORK / "odd", build, change=change)
        good, text = glm_names.report(glm_names.Map(st_read.Checkpoint(WORK / "odd")))
        assert not good and name in text.split("WRONG: ")[1], text
        code, text = run(mkimage, "make", WORK / "odd", WORK / "odd.img")
        assert code == 1 and name in text and not list(WORK.glob("odd.img*")), text
    # forms that are fine
    testdata.checkpoint(WORK / "forms", change=lambda a: (put("model.language_model.layers.0.self_attn.A_log", shape=(1, 1, 4, 1))(a),
                                                          a.__setitem__(f"{up}_global_scale", ("F32", (), a[f"{up}_global_scale"][2]))))
    must(mkimage, "make", WORK / "forms", WORK / "forms.img", "--verify")
    # names and shapes that the owner accepts by hand; never for an expert
    testdata.checkpoint(WORK / "hand", change=lambda a: (a.__setitem__("model.language_model.hc_head_fn", ("BF16", (3,), np.zeros(3, "<u2"))),
                                                         put("model.visual.downsample.weight", shape=(12, 8, 2, 1))(a)))
    for more, code in (([], 1), (["--accept", r"model\.language_model\.hc_head.*"], 1), (["--accept", r".*hc_head.*|.*downsample.*"], 0)):
        p = subprocess.run([sys.executable, HERE / "glm_names.py", WORK / "hand", *more], capture_output=True, text=True)
        assert p.returncode == code and ("accepted by hand: 2" in p.stdout) == (code == 0), p.stdout + p.stderr
        assert run(mkimage, "make", WORK / "hand", WORK / "hand.img", "--rest", WORK / "hand_rest", *more)[0] == code
    assert any("model.language_model.hc_head_fn" in st_read.File(f).tensors for f in (WORK / "hand_rest").glob("*.safetensors"))
    testdata.checkpoint(WORK / "odd2", change=put(f"{up}_scale", shape=(128, 16, 1)))
    code, text = run(mkimage, "make", WORK / "odd2", WORK / "odd2.img", "--accept", ".*")
    assert code == 1 and "expected [128, 16]" in text and not list(WORK.glob("odd2.img*")), text
    # a router that is gone: the listing says so (only the experts matter for the image)
    testdata.checkpoint(WORK / "bad_router", change=lambda a: a.pop("model.language_model.layers.3.mlp.gate.weight"))
    good, text = glm_names.report(glm_names.Map(st_read.Checkpoint(WORK / "bad_router")))
    assert not good and "layer 3: mlp.gate.weight" in text
    # only the index, no weights
    (WORK / "index").mkdir()
    for f in ("config.json", "model.safetensors.index.json"):
        shutil.copy(WORK / "nvfp4" / f, WORK / "index")
    p = subprocess.run([sys.executable, HERE / "glm_names.py", WORK / "index"], capture_output=True, text=True)
    assert p.returncode == 0 and "3 named in the index but not here" in p.stdout, p.stdout + p.stderr


def test_numbers():
    """codes, scales and rounding against the models of the repository and the formulas of the published build"""
    from fractions import Fraction as F
    r = np.random.default_rng(3)
    assert (fp4.VALUE * 2 == repo.M4.fp4_int(np.arange(16))).all() and (fp4.E4M3_INT == repo.M4.scale_int(np.arange(127))).all()
    assert (fp4.VALUE[:8] == testdata.FP4).all() and (fp4.E4M3_INT / 512 == testdata.E4).all()
    # rescale_table against whole numbers of any length
    for g in (*np.exp(r.uniform(-3, 12, 4)).astype(np.float32), np.float32(1024), np.float32(1536), np.float32(1088)):
        for k in (0, 7, 11):
            t, over, lost = fp4.rescale_table(float(g), k)
            for c in range(127):
                want = F(int(fp4.E4M3_INT[c]), 512) * F(2)**k / F(float(g))
                d = [abs(F(int(v), 512) - want) for v in fp4.E4M3_INT]
                best = [i for i in range(127) if d[i] == min(d)]
                assert t[c] == (best[0] if len(best) == 1 else next(i for i in best if i % 2 == 0)), (g, k, c)
                assert over[c] == (want > 464) and lost[c] == (want > 0 and t[c] == 0)
    # exact for every scale only with a power of two AND nothing below 2^-6; otherwise only where it happens to fit
    from fractions import Fraction as F
    codes = np.arange(1, 127, dtype=np.uint8)
    val = lambda c: F(int(fp4.E4M3_INT[c]), 512)

    def off(s, g, k):
        o, _, n = fp4.convert(s, g, k, False)
        want = [val(c) * F(2)**k / F(g) for c in s]
        bad = [val(b) != w for b, w in zip(o, want)]
        assert n["small"] == sum(b and w < F(1, 64) and c > 0 for b, w, c in zip(bad, want, o)) and n["lost"] == int((o == 0).sum()), (g, k, n)
        return sum(bad), n["lost"], n["small"]
    assert off(codes, 2.0**13, 13) == (0, 0, 0) and off(codes, 2.0**13, 11) == (16, 2, 14)
    assert off(np.arange(20, 127, 8, np.uint8), 1.5 * 2.0**13, 13) == (0, 0, 0) and off(codes, 1.5 * 2.0**13, 13)[0] > 0
    for g in np.exp(r.uniform(5, 12, 3)).astype(np.float32):
        off(codes, float(g), 8)
    # our quantiser against the rounding of the circuits' reference (fp4_block), with ties, zeros, tiny and huge numbers
    m = np.concatenate([r.normal(size=(2000, 16)), np.zeros((3, 16)), r.integers(-96, 97, (2000, 16)) / 16, r.normal(size=(500, 16)) * 2.0 ** r.integers(-14, 12, (500, 1))])
    e = np.where(m == 0, 0, np.floor(np.log2(np.maximum(np.abs(m), 1e-300)))).astype(np.int64)
    sig = np.rint(np.abs(m) * np.exp2(15.0 - e)).astype(np.int64)
    e, sig = e + (sig >> 16), np.where(sig >> 16, sig >> 1, sig)
    x = repo.VEC.element_value((m < 0).astype(np.int64), e, sig)
    want_s, want_c = repo.VEC.fp4_block((m < 0).astype(np.int64), e, sig)
    ok = np.abs(x).max(-1) < 4096
    for f in (fp4.quantise, pages.engine().quantise):
        c, s, _ = f(x, 0)
        assert (s[:, 0] == want_s)[ok].all() and (fp4.unpack(c) == want_c)[ok].all()
        c, s, n = f(np.full((1, 16), 2785.0), 0)
        assert s[0, 0] == 126 and n["over"] == 1
        assert f(np.full((1, 16), 2783.0), 0)[2]["over"] == 0
        raises(fp4.Range, f, np.full((1, 16), np.nan), 0)
    # the published build: exact if the global scale is a power of two, else within half a step of E4M3
    w = testdata.weights(r, 128, 256)
    for x in (w, w * 2.0**-9, np.repeat([[48.0], [30.0], [1.0], [0.1], [0.0], [49.0], [47.0]], 16, 1) / 512):       # groups whose scale is below 2^-6 are counted
        tops = [F(float(t)) * 512 / 6 for t in np.abs(x.astype(np.float64)).reshape(-1, 16).max(-1)]
        for f in (fp4.quantise, pages.engine().quantise):
            c, s, n = f(x, 0)
            zero = (fp4.unpack(c).reshape(-1, 16) & 7 == 0).all(-1)
            assert n["small"] == sum(t < 8 and not z and int(fp4.E4M3_INT[q]) != t for t, z, q in zip(tops, zero, s.reshape(-1))), n
    for g, exact in ((2.0**13, True), (2.0**13 * 1.3, False)):
        p, s = testdata.nvfp4(w, g)
        v = fp4.nvfp4_values(p, s, g)
        ours, f, n = fp4.convert(s, g, 12, False)
        d = np.abs(fp4.values(p, ours, 12) - v)
        assert (d == 0).all() == exact and (d <= np.abs(v) / 16 + 1e-12).all() and n == dict(over=0, lost=0, small=0) and f == 1
        ours, f, _ = fp4.convert(s, g, 12, True)
        assert (np.abs(fp4.values(p, ours, 12) * f - v) <= 1e-15 * np.abs(v)).all() and 2**-.5 <= f <= 2**.5
    raises(fp4.Range, fp4.check_nvfp4, np.array([0x7F], np.uint8), np.float32(1))
    raises(fp4.Range, fp4.check_nvfp4, np.array([1], np.uint8), np.float32(0))


def test_cells():
    """the two fast versions of scrambler and code against the models of the repository, and the way back with wrong cells"""
    r = np.random.default_rng(4)
    for eng in (pages.Fast(3, pages.build()), pages.Numpy()):
        for pl, blk, first in ((4, 10, 0), (4, 10, 16 * 1024 * 37 - 2), (7, 10, 123457), (3, 4, 1000)):
            d = np.concatenate([r.integers(0, 256, (4, 4096), np.uint8), np.zeros((1, 4096), np.uint8)])
            raw = eng.encode(d, first, pl, blk)
            assert (raw == pages.plain(d, first, pl, blk)).all()
            third = repo.part("rd_ref", "tb/hbf/ref.py")          # the third encoder of the repository
            assert third.encode(int.from_bytes(raw[0, :64].tobytes(), "little")) == int.from_bytes(raw[0, :72].tobytes(), "little")
            back, bad = eng.split(raw, first, pl, blk)
            assert (back == d).all() and len(bad) == 0
            hurt = raw.copy()
            for n in range(1, 8):                                # 1 to 7 wrong cells in words 0 to 6 of page 2, one marker in word 9, parity alone in 10
                for c in r.choice(573, n, replace=False):
                    hurt[2, 72 * (n - 1) + c // 8] ^= 1 << c % 8
            hurt[2, 72 * 9 + 71] ^= 128
            hurt[2, 72 * 10 + 71] ^= 16
            hurt[3] = 255
            back, bad = eng.split(hurt, first, pl, blk)
            notes = pages.read_page_words(hurt, back, bad, first, pl, blk)
            a = [(p - first, b, n, how) for p, b, n, how in notes]
            assert a == [(2, n - 1, n, "ok") for n in range(1, 7)] + [(2, 6, 0, "lost"), (2, 9, 0, "ok"), (2, 10, 1, "ok")] + [(3, b, 0, "erased") for b in range(64)], a
            same = (back == d).reshape(5, 64, 64).all(-1)
            assert same[[0, 1, 4]].all() and same[2].sum() == 63 and not same[2, 6]
            slow, all_ = pages.decode_plain(hurt[2:3], first + 2, pl, blk)
            assert (slow[0] == back[2])[np.r_[:384, 448:4096]].all() and [x for x in all_ if x[2] or x[3] != "ok"] == [x for x in notes if x[0] == first + 2 and (x[2] or x[3] != "ok")]


def test_bench():
    """the cells of an image are bit for bit what the functions of our benches put into the flash: soc_ref.put_flash, then scrambler and code; and
    soc_ref.expert_weights, with which the reference reads its flash, finds the weights of the checkpoint in the image"""
    conf = testdata.config(hidden=512, width=256, experts=6, layers=4, dense=1)
    testdata.checkpoint(WORK / "ck", conf=conf, seed=5)
    for stacks, nch, per_window, pl, blk, lb in ((1, 1, 1, 4, 10, 6), (1, 2, 1, 4, 10, 6), (2, 2, 2, 3, 4, 6), (3, 4, 3, 2, 5, 6)):
        img = WORK / f"b{stacks}{nch}{per_window}.img"
        must(mkimage, "make", WORK / "ck", img, "--channels", nch, "--stacks", stacks, "--layers-per-window", per_window, "--plane-bits", pl, "--page-bits", blk,
             "--block-bits", lb)
        man = json.loads(Path(f"{img}.json").read_text())
        lay = mkimage.layout_of(man)
        k = man["numbers"]["k"]
        m = glm_names.Map(st_read.Checkpoint(WORK / "ck"))
        w = {}
        for l in lay.layers:
            for e in range(lay.experts):
                w[l, e] = []
                for j, x in enumerate(("gate", "up", "down")):     # the data that the benches would take: codes as numbers, scales by the rule
                    at = f"model.language_model.layers.{l}.mlp.experts.{e}.{x}_proj."
                    c, s, g = (m.ck.read(at + p) for p in ("weight_packed", "weight_scale", "weight_global_scale"))
                    c = np.stack([c & 15, c >> 4], -1).reshape(len(c), -1).astype(np.int64)
                    w[l, e].append((c, fp4.rescale_table(float(g[0]), k["down" if x == "down" else "gate_up"])[0][s].astype(np.int64)))
        # the checkpoint holds 3 expert layers; the benches keep all layers of a stack and channel in one run of pages, a window holds per_window of them
        ref, t, mem = bench(lay, w, k, None)
        raw = np.fromfile(img, np.uint8).reshape(lay.windows, lay.stride, pages.RAW)
        n = per_window * lay.per_stack * lay.pages
        for w_no in range(lay.windows):
            i = lay.window_info(w_no)
            g = w_no // (stacks * nch)
            want = mem.flash[i["stack"], i["channel"]].transpose(1, 0, 2).reshape(-1, pages.DATA)[g * n:(g + 1) * n]     # page = 4 x page of the lane + lane
            assert len(want) == i["pages"] == man["windows"][w_no]["pages"]
            some = slice(None) if w_no == 0 else slice(0, 12)      # the models of the repository take a while: all of window 0, 12 pages of the others
            assert (raw[w_no, :i["pages"]][some] == pages.plain(want[some], 0, pl, blk)).all(), (stacks, nch, w_no)
            assert (raw[w_no, :i["pages"]] == pages.Numpy().encode(want, 0, pl, blk)).all()
        # back again: our own reading of the flash, on data that come out of the image
        flash = {}
        for w_no in range(lay.windows):
            i = lay.window_info(w_no)
            d, bad = pages.engine().split(raw[w_no, :i["pages"]], 0, pl, blk)
            assert not len(bad)
            flash.setdefault((i["stack"], i["channel"]), []).append(d)
        mem.flash = {key: np.concatenate(v).reshape(-1, 4, pages.DATA).transpose(1, 0, 2) for key, v in flash.items()}
        for l, e in ((lay.layers[0], 0), (lay.layers[-1], lay.experts - 1), (lay.layers[1], 3)):
            f = dict(t.consts)
            first = lay.layers.index(l) * lay.per_stack * sum(t.shape_e["pages"])
            got = ref.expert_weights(t, mem, e // lay.per_stack, first, 0, e % lay.per_stack, f)
            for (gc, gs), (c, s) in zip(got, w[l, e]):
                assert (gc == c).all() and (gs == s).all(), (l, e)
        must(ckimage, img, "--source", WORK / "ck")
        must(ckimage, img, "--source", WORK / "ck", "--engine", "numpy", "--layers", lay.layers[0], "--experts", "0")
        # without C: the same file (in the package with two channels, the other cases differ only in numbers)
        if nch == 2:
            must(mkimage, "make", WORK / "ck", WORK / f"slow{stacks}.img", "--channels", nch, "--stacks", stacks, "--layers-per-window", per_window, "--plane-bits", pl,
                 "--page-bits", blk, "--block-bits", lb, "--engine", "numpy", "--k", f"{k['gate_up']},{k['down']}")
            assert (WORK / f"slow{stacks}.img").read_bytes() == img.read_bytes(), "numpy and C give different images"
            os.unlink(WORK / f"slow{stacks}.img")
        os.unlink(img)


def test_builds():
    """all three builds and both ways to treat the scale per tensor go through and back; the error is what it should be"""
    err = {}
    for build in ("nvfp4", "fp8", "float"):
        w = testdata.checkpoint(WORK / f"c_{build}", build, seed=6)
        for mode in ("round", "factor") if build == "nvfp4" else ("round",):
            img = WORK / f"{build}_{mode}.img"
            must(mkimage, "make", WORK / f"c_{build}", img, "--scale", mode, "--verify")
            text = must(ckimage, img, "--source", WORK / f"c_{build}")
            man = json.loads(Path(f"{img}.json").read_text())
            lay, k = mkimage.layout_of(man), man["numbers"]["k"]
            fd = os.open(img, os.O_RDONLY)
            n, d = 0.0, 0.0
            for r in man["experts"]:                             # against the floats from which the checkpoint was made
                data, _ = pages.engine().split(mkimage.read_at(fd, r["offset"][0], r["pages"]), r["page"], lay.pl_lg, lay.blk_lg)
                (gu, down), _ = lay.unlay([data])
                x = w[r["layer"], r["expert"]]
                for a, (c, s), q, f in ((x["gate"], [y[:lay.width] for y in gu], k["gate_up"], r["factor"][0]),
                                        (x["up"], [y[lay.width:] for y in gu], k["gate_up"], r["factor"][1]), (x["down"], down, k["down"], r["factor"][2])):
                    n, d = n + ((fp4.values(c, s, q) * f - a) ** 2).sum(), d + (a.astype(float)**2).sum()
            os.close(fd)
            err[build, mode] = (n / d) ** .5
    print("   error against the original floats:", {" ".join(a): f"{100 * b:.2f} %" for a, b in err.items()})
    assert max(err.values()) < 0.13 and abs(err["float", "round"] - err["fp8", "round"]) < 0.01 and err["nvfp4", "factor"] <= err["nvfp4", "round"]
    # a checkpoint with all experts in one tensor, as transformers holds them
    conf = testdata.config(layers=4, dense=3)

    def fuse(a):
        at = "model.language_model.layers.3.mlp.experts"
        x = {k: np.stack([a.pop(f"{at}.{e}.{k}_proj.weight")[2] for e in range(8)]) for k in ("gate", "up", "down")}
        gu = np.concatenate([x["gate"], x["up"]], 1)
        a[f"{at}.gate_up_proj"], a[f"{at}.down_proj"] = ("BF16", gu.shape, gu), ("BF16", x["down"].shape, x["down"])
    testdata.checkpoint(WORK / "one", "float", conf, seed=7)
    testdata.checkpoint(WORK / "fused", "float", conf, seed=7, change=fuse)
    for n in ("one", "fused"):
        must(mkimage, "make", WORK / n, WORK / f"{n}.img")
    a, b = (json.loads((WORK / f"{n}.img.json").read_text())["experts"] for n in ("one", "fused"))
    assert [x["data_sha256"] for x in a] == [x["data_sha256"] for x in b]
    must(ckimage, WORK / "fused.img", "--source", WORK / "fused")
    # a file with fused experts stays until the last of them is in the image: one tensor per file, each expert needs two of them
    a = json.loads((WORK / "fused/model.safetensors.index.json").read_text())["weight_map"]
    ck = st_read.Checkpoint(WORK / "fused")
    st_read.write_checkpoint(WORK / "apart", [{n: (ck.entry(n).dtype, ck.entry(n).shape, ck.read(n))} for n in a], conf)
    hold = [WORK / "apart" / st_read.Checkpoint(WORK / "apart").file_of(f"model.language_model.layers.3.mlp.experts.{x}_proj") for x in ("gate_up", "down")]
    cmd = ["make", WORK / "apart", WORK / "apart.img"]
    for stop in (1, 6):
        code, text = run(mkimage, *cmd, "--verify", "--stop-after", stop)
        assert code == 3 and not any(f"needed: {h}" in text for h in hold), text
    assert all(f"needed: {h}" in must(mkimage, *cmd, "--verify") for h in hold)
    must(mkimage, *cmd, "--rest", WORK / "apart_rest", "--delete-done")
    assert not any(h.exists() for h in hold) and not list((WORK / "apart").glob("*.safetensors"))


def test_planted():
    """wrong cells: 1 to 6 are corrected and counted, 7 or more are reported as lost; changes that nobody planted never pass"""
    testdata.checkpoint(WORK / "p", seed=8)
    a = ["make", WORK / "p"]
    must(mkimage, *a, WORK / "p6.img", *[x for n in range(1, 7) for x in ("--flip", f"{n % 3}:{7 * n}:{n * 9}:{n}")])
    text = must(ckimage, WORK / "p6.img", "--source", WORK / "p")
    assert "6 words corrected (21 cells), 0 lost" in text, text
    for n in (7, 8, 12):
        must(mkimage, *a, WORK / f"p{n}.img", "--flip", f"1:20:33:{n}")
        code, text = run(ckimage, WORK / f"p{n}.img", "--source", WORK / "p")
        assert code == 1 and f"window 1 page 20 word 33: lost, {n} wrong cells were planted" in text and " 1 lost on 1 pages" in text and " 64 words of 1 pages are missing" in text, text
    must(mkimage, *a, WORK / "p3.img", *[x for f in ("1:20:33:7", "1:20:34:9", "1:21:0:8") for x in ("--flip", f)])
    assert " 3 lost on 2 pages" in run(ckimage, WORK / "p3.img")[1]
    must(mkimage, *a, WORK / "p0.img")
    size = (WORK / "p0.img").stat().st_size
    man = (WORK / "p0.img.json").read_text()

    def damaged(change, *args):
        shutil.copy(WORK / "p0.img", WORK / "d.img")
        with open(WORK / "d.img", "r+b") as f:
            change(f)
        return run(ckimage, WORK / "d.img", "--manifest", WORK / "p0.img.json", *args)

    def one(f, at=4608 * 50 + 1000):
        f.seek(at)
        b = f.read(1)
        f.seek(at)
        f.write(bytes([b[0] ^ 1]))
    for args in (["--quick"], [], ["--source", WORK / "p"]):
        code, text = damaged(one, *args)
        assert code == 1 and "not those that were written" in text, text

    def swap(f):                                                # two pages change places: every word is a code word, but not in this place
        f.seek(0)
        x, y = f.read(4608), f.read(4608)
        f.seek(0)
        f.write(y + x)
    code, text = damaged(swap)
    assert code == 1 and "data differ" in text
    assert damaged(lambda f: f.truncate(size - 4608))[0] == 1
    # a manifest that was changed together with the image does not help against the checkpoint
    m = json.loads(man)
    lay = mkimage.layout_of(m)
    eng = pages.engine()
    raw = np.fromfile(WORK / "p0.img", np.uint8).reshape(-1, 4608)
    d, _ = eng.split(raw[:lay.pages], 0, 4, 10)
    d[0, 64] ^= 2
    new = eng.encode(d, 0, 4, 10)
    m["experts"][0]["data_sha256"], m["experts"][0]["raw_sha256"] = [mkimage.sha(d)], [mkimage.sha(new)]
    raw[:lay.pages] = new
    raw.tofile(WORK / "e.img")
    (WORK / "e.img.json").write_text(json.dumps(m))
    assert run(ckimage, WORK / "e.img")[0] == 0
    code, text = run(ckimage, WORK / "e.img", "--source", WORK / "p")
    assert code == 1 and "1 codes and 0 scales differ" in text, text

    def forged(change):
        """The manifest after a change, with the undamaged image, against the checkpoint"""
        x = json.loads(man)
        change(x)
        (WORK / "f.json").write_text(json.dumps(x))
        return run(ckimage, WORK / "p0.img", "--manifest", WORK / "f.json", "--source", WORK / "p")
    assert forged(lambda x: None)[0] == 0
    for name, change, why in (("no windows", lambda x: x.update(windows=[]), "lists 0 windows"), ("one window less", lambda x: x["windows"].pop(), "windows, not 0 to"),
                              ("a window twice", lambda x: x["windows"].append(x["windows"][0]), "windows, not 0 to"),
                              ("a window too many", lambda x: x["windows"].append({**x["windows"][0], "window": 99}), "window 99: its description"),
                              ("wrong place", lambda x: x["windows"][1].update(offset=0), "window 1: its description"),
                              ("wrong layers", lambda x: x["windows"][1].update(layers=[2]), "window 1: its description"),
                              ("not complete", lambda x: x["windows"][1].update(complete=False), "window 1 is not complete"),
                              ("expert twice", lambda x: x["experts"].append(x["experts"][0]), "more than once"),
                              ("expert gone", lambda x: x["experts"].pop(), "1 experts are not in the image"),
                              ("factor", lambda x: x["experts"][2].update(factor=[1.0, 1.0, 1.5]), "down: factor 1.5, 1.0 expected"),
                              ("counter", lambda x: x["experts"][2].update(small=x["experts"][2]["small"] + 1), "in the manifest")):
        code, text = forged(change)
        assert code == 1 and why in text, (name, text)
    # filling that is not zero, and an erased word: with checksums that fit, only the look at the thing itself can tell
    raw = np.fromfile(WORK / "p0.img", np.uint8).reshape(-1, 4608)
    for name in ("filling", "erased"):
        new, x = raw.copy(), json.loads(man)
        d, _ = eng.split(raw[:lay.pages], 0, 4, 10)
        if name == "filling":
            at = d.reshape(-1, 4, 4096)[:lay.lane_pages[0], 0].reshape(-1, 64)
            assert lay.beats[0] < len(at) and not at[lay.beats[0]:].any()
            page, word = divmod(lay.beats[0], 64)
            d[4 * page, 64 * word] = 1
            new[:lay.pages] = eng.encode(d, 0, 4, 10)
        else:
            new[5, :72] = 255
            d, no = eng.split(new[:lay.pages], 0, 4, 10)
            pages.read_page_words(new[:lay.pages], d, no, 0, 4, 10)
        x["experts"][0]["data_sha256"], x["experts"][0]["raw_sha256"] = [mkimage.sha(d)], [mkimage.sha(new[:lay.pages])]
        new.tofile(WORK / "g.img")
        (WORK / "g.img.json").write_text(json.dumps(x))
        code, text = run(ckimage, WORK / "g.img", *(["--source", WORK / "p"] if name == "filling" else []))
        assert code == 1 and ("filling behind a part" in text if name == "filling" else "word 0: erased" in text), (name, text)


def test_continue():
    """stopped (also in the middle of a line of the journal) and continued: the same image byte for byte; file by file with deletion; other options refused"""
    w = testdata.checkpoint(WORK / "s", seed=9, files=5)
    must(mkimage, "make", WORK / "s", WORK / "s0.img")
    want, man = (WORK / "s0.img").read_bytes(), json.loads((WORK / "s0.img.json").read_text())
    cmd = ["make", WORK / "s", WORK / "s1.img"]
    for n in (5, 9):
        code, text = run(mkimage, *cmd, "--stop-after", n)
        assert code == 3 and "NOT COMPLETE" in text
    j = WORK / "s1.img.journal"
    j.write_bytes(j.read_bytes()[:-20])                          # the last line was cut short
    assert run(ckimage, WORK / "s1.img")[0] == 1 and run(ckimage, WORK / "s1.img", "--partial")[0] == 0
    code, text = run(mkimage, *cmd, "--channels", 2)
    assert code == 1 and "different: image, layout" in text
    must(mkimage, *cmd)
    got = json.loads((WORK / "s1.img.json").read_text())
    assert (WORK / "s1.img").read_bytes() == want and got["experts"] == man["experts"] and got["complete"]
    assert "0 experts" in must(mkimage, *cmd)
    # file by file: one file at a time comes, what is done goes
    names = sorted(p.name for p in (WORK / "s").glob("*.safetensors"))
    shutil.copytree(WORK / "s", WORK / "full")
    (WORK / "t").mkdir()
    for f in ("config.json", "model.safetensors.index.json"):
        shutil.copy(WORK / "s" / f, WORK / "t")
    cmd = ["make", WORK / "t", WORK / "t.img", "--k", f"{man['numbers']['k']['gate_up']},{man['numbers']['k']['down']}", "--rest", WORK / "rest", "--delete-done"]
    most = 0
    for i, n in enumerate(names):
        shutil.copy(WORK / "s" / n, WORK / "t")
        most = max(most, len(list((WORK / "t").glob("*.safetensors"))))
        code, text = run(mkimage, *cmd)
        assert code == (0 if i == len(names) - 1 else 3), text
    assert most <= 3 and not list((WORK / "t").glob("*.safetensors")), most
    assert (WORK / "t.img").read_bytes() == want
    must(ckimage, WORK / "t.img", "--source", WORK / "full")
    # nothing got lost: image + rest = checkpoint
    a, have = glm_names.Map(st_read.Checkpoint(WORK / "full")), {}
    for f in (WORK / "rest").glob("*.safetensors"):
        s = st_read.File(f)
        have |= {n: s.read(n) for n in s.tensors}
    for n, o in a.objects.items():
        if o.kind == "expert" and o.param != "input_global_scale" and o.layer != 5:
            assert n not in have
        else:
            assert (have.pop(n) == a.ck.read(n)).all(), n
    assert not have
    # no file goes before its other tensors are copied, and none whose experts nobody read back
    for stop in (24, 23):
        d = WORK / f"keep{stop}"
        shutil.copytree(WORK / "full", d)
        if stop == 24:                                          # stopped after the last expert, before the rest was copied
            code, text = run(mkimage, "make", d, WORK / f"k{stop}.img", "--rest", WORK / f"r{stop}", "--delete-done", "--stop-after", stop)
            assert code == 3 and len(list(d.glob("*.safetensors"))) == 5, text
        else:                                                   # all but one written without --verify
            run(mkimage, "make", d, WORK / f"k{stop}.img", "--stop-after", stop)
            text = must(mkimage, "make", d, WORK / f"k{stop}.img", "--rest", WORK / f"r{stop}", "--delete-done")
            assert "without --verify" in text and len(list(d.glob("*.safetensors"))) >= 3, text
    code, text = run(mkimage, "make", WORK / "full", WORK / "u.img", "--delete-done")
    assert code == 1 and "--rest" in text
    # another checkpoint under the same names
    run(mkimage, "make", WORK / "full", WORK / "v.img", "--stop-after", 2)
    for files, why in ((5, "not the file it was"), (4, "belongs to another image; different: image, tensors_and_files_sha256")):
        testdata.checkpoint(WORK / f"full{files}", seed=10, files=files)
        shutil.rmtree(WORK / "full")
        shutil.move(WORK / f"full{files}", WORK / "full")
        code, text = run(mkimage, "make", WORK / "full", WORK / "v.img")
        assert code == 1 and why in text, text


def test_safe():
    """nothing that the owner can type hurts his checkpoint: folders, links, old journals, damage between two runs, two runs at once, odd options"""
    sums = lambda d: {p.name: p.read_bytes() for p in Path(d).iterdir() if p.is_file()}
    conf = testdata.config(layers=3, dense=2, draft=0)
    testdata.checkpoint(WORK / "ck", conf=conf, seed=12, files=6)        # the first file holds no expert
    want, first = sums(WORK / "ck"), "model-00001-of-00006.safetensors"
    assert not any(".experts." in n for n in st_read.File(WORK / "ck" / first).tensors)
    (WORK / "link").symlink_to(WORK / "ck")
    (WORK / "links").mkdir()
    for n in want:
        (WORK / "links" / n).symlink_to(WORK / "ck" / n)
    # --rest into the checkpoint itself, straight, over links, through the folder of the files behind the links
    for ck, rest in (("ck", WORK / "ck"), ("ck", WORK / "link"), ("link", WORK / "ck"), ("ck", WORK / "links/../ck"), ("links", WORK / "ck"), ("links", WORK / "links")):
        for more in ([], ["--delete-done"]):
            code, text = run(mkimage, "make", WORK / ck, WORK / "a.img", "--rest", rest, *more)
            assert code == 1 and ("folder of the checkpoint" in text or more and "are links" in text) and sums(WORK / "ck") == want, text
            assert not list(WORK.glob("a.img*")), "something was written"
    # files that are links: nothing would be freed
    code, text = run(mkimage, "make", WORK / "links", WORK / "a.img", "--rest", WORK / "r", "--delete-done")
    assert code == 1 and "are links" in text and len(sums(WORK / "links")) == len(want)
    # a strange file in the folder of the rest is never written over
    for n in (first, "config.json"):
        shutil.rmtree(WORK / "r", ignore_errors=True)
        (WORK / "r").mkdir()
        testdata.checkpoint(WORK / "other", conf=testdata.config(hidden=384, layers=3, dense=2, draft=0), files=6)
        shutil.copy(WORK / "other" / n, WORK / "r")
        code, text = run(mkimage, "make", WORK / "ck", WORK / "a.img", "--rest", WORK / "r")
        assert code == 1 and "not touched" in text and (WORK / "r" / n).read_bytes() == (WORK / "other" / n).read_bytes() and not list(WORK.glob("a.img*")), text
    # the manifest would take the place of config.json
    assert run(mkimage, "make", WORK / "ck", WORK / "ck/config")[0] == 1 and sums(WORK / "ck") == want

    # damage between a run with --verify and one with --delete-done: what the journal says is old
    def zero(f):
        with open(f, "r+b") as h:
            h.write(bytes(f.stat().st_size))

    def bit(f, at=-5000):
        b = bytearray(f.read_bytes())
        b[at] ^= 1
        f.write_bytes(b)

    def begun(name):
        d = WORK / name
        shutil.copytree(WORK / "ck", d / "ck")
        must(mkimage, "make", d / "ck", d / "i.img", "--rest", d / "r", "--verify")
        return d, ["make", d / "ck", d / "i.img", "--rest", d / "r", "--delete-done"]
    files = lambda d: sorted(p.name for p in (d / "ck").glob("*.safetensors"))
    holds = [n for n in want if n.endswith(".safetensors") and any(".experts." in t for t in st_read.File(WORK / "ck" / n).tensors)]
    for name, hurt, code, stay, why in (
            ("nothing", lambda d: None, 0, [], "deleted"),
            ("image", lambda d: zero(d / "i.img"), 1, holds, "damaged in the image"),
            ("copy", lambda d: bit(d / "r" / first), 1, [first], "is damaged"),
            ("source", lambda d: bit(d / "ck" / first), 1, sorted(holds + [first]), "not the file it was"),
            ("size", lambda d: (d / "r" / first).write_bytes(b"x"), 1, None, "not the copy that was made"),
            ("folder", lambda d: shutil.rmtree(d / "r"), 0, [], "deleted")):
        d, cmd = begun(name)
        hurt(d)
        got, text = run(mkimage, *cmd)
        assert got == code and why in text and ("\nCOMPLETE" in text) == (code == 0) and (set(files(d)) >= set(stay) if stay is not None else len(files(d)) == 6), (name, got, files(d), text)
        if name in ("nothing", "folder"):                       # everything went, and everything is still there: in the image and in the copy
            have = {n: f.read(n) for f in map(st_read.File, (d / "r").glob("*.safetensors")) for n in f.tensors}
            m = glm_names.Map(st_read.Checkpoint(WORK / "ck"))
            assert all((have[n] == m.ck.read(n)).all() for n in m.others())
            must(ckimage, d / "i.img", "--source", WORK / "ck")
        shutil.rmtree(d)
    # one byte of a large file changes where the fingerprint does not look: the last look reads everything
    d, cmd = begun("late")
    finger, st_read.File.fingerprint = st_read.File.fingerprint, lambda f: "x"
    try:
        for p in d.glob("i.img*"):
            p.unlink()
        shutil.rmtree(d / "r")
        must(mkimage, *cmd[:-1], "--verify")
        bit(d / "ck" / first)
        code, text = run(mkimage, *cmd)
        assert code == 1 and "it is not the file that was read" in text and files(d) == [first], text
    finally:
        st_read.File.fingerprint = finger
    # a disk that writes the copy wrongly
    d, write = WORK / "disk", st_read.write
    shutil.copytree(WORK / "ck", d / "ck")

    def wrong(path, *x):
        write(path, *x)
        bit(Path(path), -1)
    st_read.write = wrong
    try:
        code, text = run(mkimage, "make", d / "ck", d / "i.img", "--rest", d / "r", "--delete-done")
    finally:
        st_read.write = write
    assert code == 1 and "reads back differently" in text and len(files(d)) == 6, text
    # two runs at once
    j = mkimage.Journal(WORK / "two.img.journal", {})
    (WORK / "two.img").write_bytes(b"")
    code, text = run(mkimage, "make", WORK / "ck", WORK / "two.img", "--k", "10,10")
    assert code == 1 and "another run" in text, text
    j.close()
    # options that make no sense: a reason, no traceback, nothing written
    for o in ("--channels=0", "--channels=3", "--channels=-1", "--stacks=0", "--stacks=3", "--layers-per-window=0", "--plane-bits=0", "--block-bits=-1", "--page-bits=99", "--layers=9",
              "--layers=5-3", "--layers=x", "--k=5", "--k=a,b", "--flip=0:0:64:1", "--flip=9:0:0:1", "--flip=x"):
        code, text = run(mkimage, "make", WORK / "ck", WORK / "o.img", o)
        assert code == 1 and "REFUSED" in text and not list(WORK.glob("o.img*")), (o, text)
    assert run(mkimage, "make", WORK / "ck", WORK / "no/folder.img")[0] == 1
    assert run(mkimage, "make", WORK / "ck", WORK / "o.img", "--rest", WORK / "r2", "--delete-done", "--no-source-sha")[0] == 1


def test_scale():
    """k from the files, the largest that fits; a k that is too large stops the run; what falls below 2^-6 is counted in the manifest"""
    for build in ("nvfp4", "fp8", "float"):                      # the largest scale by hand: k makes it 224 < scale <= 448
        testdata.checkpoint(WORK / f"k_{build}", build, seed=11)
        ck = st_read.Checkpoint(WORK / f"k_{build}")
        k = [int(x) for x in must(mkimage, "scan", WORK / f"k_{build}").strip().splitlines()[-1].split()[1].split(",")]
        for part, which in ((0, ("gate", "up")), (1, ("down",))):
            top = 0
            for l in (2, 3, 4):
                for e in range(8):
                    for x in which:
                        at = f"model.language_model.layers.{l}.mlp.experts.{e}.{x}_proj.weight"
                        if build == "nvfp4":
                            top = max(top, testdata.E4[ck.read(f"{at}_scale").max()] / float(ck.read(f"{at}_global_scale")[0]))
                        elif build == "fp8":
                            top = max(top, float(ck.read(f"{at}_scale_inv").max()) * 448 / 6)
                        else:
                            top = max(top, float(np.abs(st_read.to_float(ck.read(at), "BF16")).max()) / 6)
            assert 224 < top * 2.0 ** k[part] <= 448, (build, part, k, top)
    testdata.checkpoint(WORK / "k", seed=11)
    text = must(mkimage, "scan", WORK / "k")
    k = [int(x) for x in text.strip().splitlines()[-1].split()[1].split(",")]
    must(mkimage, "make", WORK / "k", WORK / "k.img")
    assert json.loads((WORK / "k.img.json").read_text())["numbers"]["k"] == dict(gate_up=k[0], down=k[1])
    code, text = run(mkimage, "make", WORK / "k", WORK / "k2.img", "--k", f"{k[0] + 2},{k[1]}")
    assert code == 1 and "above 448" in text
    must(mkimage, "make", WORK / "k", WORK / "k4.img", "--k", f"{k[0] - 9},{k[1] - 9}")
    for img, least in (("k.img", 0), ("k4.img", 1000)):
        x = json.loads((WORK / f"{img}.json").read_text())
        n, ck = 0, st_read.Checkpoint(WORK / "k")
        for e in x["experts"]:
            for y in ("gate", "up", "down"):
                at = f"model.language_model.layers.{e['layer']}.mlp.experts.{e['expert']}.{y}_proj.weight"
                v = testdata.E4[ck.read(f"{at}_scale")] / float(ck.read(f"{at}_global_scale")[0]) * 2.0 ** x["numbers"]["k"]["down" if y == "down" else "gate_up"]
                n += int(((v > 2.0**-10) & (v < 2.0**-6) & (v * 512 != np.rint(v * 512))).sum())
        assert n == x["totals"]["scales_small"] >= least, (img, n, x["totals"])
        must(ckimage, WORK / img, "--source", WORK / "k")
    os.unlink(next((WORK / "k").glob("*-00002-*")))
    code, text = run(mkimage, "make", WORK / "k", WORK / "k3.img")
    assert code == 1 and "give it with --k" in text


def test_real_shape():
    """one expert of GLM's true size, 4,096 x 2,048, through the tools in a process of its own, with its peak of memory"""
    conf = testdata.config(hidden=4096, width=2048, experts=2, layers=1, dense=0, draft=0)
    testdata.checkpoint(WORK / "g", conf=conf, files=1)
    for args in (["mkimage.py", "make", WORK / "g", WORK / "g.img"], ["ckimage.py", WORK / "g.img", "--source", WORK / "g"]):
        p = subprocess.run([sys.executable, HERE / args[0], *args[1:]], capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
        peak = int(p.stdout.split("peak memory ")[1].split()[0])
        print("  ", next(x for x in p.stdout.splitlines() if "peak memory" in x))
        assert peak < 1024, peak
    man = json.loads((WORK / "g.img.json").read_text())
    assert man["totals"]["pages_of_an_expert_per_channel"] == 3456 and man["experts"][1]["page"] == 3456 and man["totals"]["raw_bytes"] == 2 * 3456 * 4608
    # first, middle and last weight by hand: page, lane, beat and byte from the description in the README, cells by the plain models
    ck = st_read.Checkpoint(WORK / "g")
    raw = np.fromfile(WORK / "g.img", np.uint8).reshape(-1, 4608)
    for matrix, row, col in (("gate", 0, 0), ("up", 0, 1), ("up", 2047, 4095), ("down", 4095, 2047), ("gate", 1234, 777), ("down", 33, 130)):
        if matrix == "down":
            out, part, units = row, 2304 // 4, 16
        else:
            out, part, units = row // 16 * 32 + row % 16 // 4 * 8 + 4 * (matrix == "up") + row % 4, 0, 32
        group, lane, o = out // 32, out % 32 // 8, out % 8
        beat = (group * units + col // 128) * 9 + 1 + col % 128 // 16
        page = 3456 + 4 * (part + beat // 64) + lane             # expert 1
        d, _ = pages.decode_plain(raw[page:page + 1], page, 4, 10)
        code = d[0, 64 * (beat % 64) + 8 * o + col % 16 // 2] >> 4 * (col % 2) & 15
        p = ck.read(f"model.language_model.layers.0.mlp.experts.1.{matrix}_proj.weight_packed", row)
        assert code == p[col // 2] >> 4 * (col % 2) & 15, (matrix, row, col)


def main():
    global WORK
    want = sys.argv[1:]
    tests = {k[5:]: f for k, f in globals().items() if k.startswith("test_")}
    if set(want) - set(tests):
        sys.exit(f"tests: {' '.join(tests)}")
    failed = []
    for name, f in tests.items():
        if want and name not in want:
            continue
        WORK, t = Path(tempfile.mkdtemp(prefix="image_")), time.time()
        try:
            f()
            print(f"PASS {name:10} {time.time() - t:5.1f} s  {f.__doc__.splitlines()[0]}", flush=True)
        except Exception:
            traceback.print_exc()
            print(f"FAIL {name}", flush=True)
            failed.append(name)
        finally:
            shutil.rmtree(WORK)
    print(f"{'FAILED: ' + ' '.join(failed) if failed else 'all passed'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
