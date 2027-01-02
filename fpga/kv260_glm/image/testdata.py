"""Small checkpoints with the names and formats of the real builds, for the tests. The 4-bit build is made as llm-compressor makes it, written from the source of
compressed-tensors (qhelpers.py generate_gparam and calculate_qparams, fp4_utils.py cast_to_fp4) and not with the functions of fp4.py."""
import numpy as np

import glm_names
import st_read

E4 = st_read.E4M3_VALUE[:127].astype(np.float64)
FP4 = np.array([0, .5, 1, 1.5, 2, 3, 4, 6])


def config(hidden=256, width=128, experts=8, layers=5, dense=2, vocab=64, draft=1):
    return dict(model_type="glm5_next", text_config=dict(vocab_size=vocab, hidden_size=hidden, intermediate_size=384, moe_intermediate_size=width,
                num_hidden_layers=layers, num_attention_heads=4, n_shared_experts=1, n_routed_experts=experts, kv_lora_rank=32, q_lora_rank=64, v_head_dim=32,
                qk_nope_head_dim=32, index_head_dim=16, index_n_heads=4, index_kpool=16, linear_head_dim=16, linear_num_heads=4, linear_conv_kernel_dim=4,
                hc_mult=4, first_k_dense_replace=dense, num_nextn_predict_layers=draft),
                vision_config=dict(depth=1, hidden_size=8, num_heads=2, patch_size=2, out_hidden_size=12, intermediate_size=16, projection_intermediate_size=20))


def bf16(x):
    """float -> BF16 codes, nearest, ties to even"""
    u = np.asarray(x, np.float32).view(np.uint32)
    return ((u + 0x7FFF + (u >> 16 & 1)) >> 16).astype(np.uint16)


def to_e4m3(x):
    """nearest E4M3 code, ties to even, no number above 448"""
    a = np.abs(np.asarray(x, np.float64))
    i = np.clip(np.searchsorted(E4, a), 1, 126)
    d = (a - E4[i - 1]) - (E4[i] - a)
    c = np.where((d > 0) | ((d == 0) & (i % 2 == 0)), i, i - 1)
    return (c | np.signbit(x) * 128).astype(np.uint8)


def nvfp4(w, global_scale):
    """(packed, scale codes) of one matrix"""
    g = np.float32(global_scale)
    top = np.abs(w).reshape(len(w), -1, 16).max(-1).astype(np.float32)
    s = to_e4m3(top / np.float32(6) * g)
    s = np.where(s == 0, 1, s).astype(np.uint8)
    x = w.astype(np.float32) / np.repeat(E4[s].astype(np.float32) / g, 16, 1)
    a = np.abs(x)
    c = (a > .25).astype(np.uint8) + (a >= .75) + (a > 1.25) + (a >= 1.75) + (a > 2.5) + (a >= 3.5) + (a > 5)
    c = (c | np.signbit(x) << 3).astype(np.uint8).reshape(len(w), -1, 2)
    return c[..., 0] | c[..., 1] << 4, s


def fp8_block(w):
    """(E4M3 codes, FP32 scale per 128 x 128)"""
    r, c = -(-w.shape[0] // 128), -(-w.shape[1] // 128)
    inv = np.array([[np.abs(w[128 * i:128 * i + 128, 128 * j:128 * j + 128]).max() / 448 for j in range(c)] for i in range(r)], np.float32)
    return to_e4m3(w / np.repeat(np.repeat(inv, 128, 0), 128, 1)[:w.shape[0], :w.shape[1]].astype(np.float64)), inv


def weights(rng, rows, cols, std=0.01):
    """Rows and columns of different size and a few large numbers, as trained matrices have them."""
    return (rng.standard_t(6, (rows, cols)) * std * np.exp(rng.normal(0, .25, (rows, 1))) * np.exp(rng.normal(0, .25, (1, cols)))).astype(np.float32)


def expert(rng, hidden, width):
    std = 0.01 * np.exp(rng.normal(0, .4))
    return dict(gate=weights(rng, width, hidden, std), up=weights(rng, width, hidden, std), down=weights(rng, hidden, width, std))


def tensors(build, prefix, w):
    """Tensors of one expert as the build has them"""
    out = {}
    g = {k: np.float32(448 * 6) / max(np.abs(w[j]).max() for j in ((k,) if k == "down" else ("gate", "up"))) for k in w}     # gate and up share one
    for k, x in w.items():
        n, (o, i) = f"{prefix}.{k}_proj", x.shape
        if build == "nvfp4":
            p, s = nvfp4(x, g[k])
            out |= {f"{n}.weight_packed": ("U8", (o, i // 2), p), f"{n}.weight_scale": ("F8_E4M3", (o, i // 16), s),
                    f"{n}.weight_global_scale": ("F32", (1,), np.array([g[k]], "<f4")), f"{n}.input_global_scale": ("F32", (1,), np.array([100], "<f4"))}
        elif build == "fp8":
            c, inv = fp8_block(x)
            out |= {f"{n}.weight": ("F8_E4M3", (o, i), c), f"{n}.weight_scale_inv": ("F32", inv.shape, inv)}
        else:
            out[f"{n}.weight"] = ("BF16", (o, i), bf16(x))
    return out


def checkpoint(folder, build="nvfp4", conf=None, files=3, seed=1, change=None):
    """Writes a whole checkpoint and returns {(layer, expert): {matrix: floats}}. change(dict of tensors): last word before it is written."""
    conf, rng = conf or config(), np.random.default_rng(seed)
    m, all_, w = glm_names.Model(conf), {}, {}
    c = m.c
    put = lambda n, shape: all_.__setitem__(n, ("BF16", shape, bf16(rng.normal(size=shape))))
    put("model.language_model.embed_tokens.weight", (c.vocab_size, c.hidden_size))
    for l in [*range(c.num_hidden_layers), *m.mtp]:
        at = f"model.language_model.layers.{l}"
        for n, (_, shape) in m.layer(l).items():
            put(f"{at}.{n}", shape)
        if l in m.mtp or not m.dense[l]:
            for e in range(c.n_routed_experts):
                w[l, e] = expert(rng, c.hidden_size, c.moe_intermediate_size)
                all_ |= tensors("float" if l in m.mtp and build == "nvfp4" else build, f"{at}.mlp.experts.{e}", w[l, e])
    put("model.language_model.norm.weight", (c.hidden_size,))
    put("lm_head.weight", (c.vocab_size, c.hidden_size))
    for n, shape in {"patch_embed.proj.weight": (8, 3, 2, 2, 2), "patch_embed.proj.bias": (8,), "blocks.0.attn.qkv.weight": (24, 8), "blocks.0.attn.q_norm.weight": (4,),
                     "blocks.0.mlp.down_proj.bias": (8,), "merger.gate_proj.weight": (20, 12), "merger.post_projection_norm.bias": (12,),
                     "downsample.weight": (12, 8, 2, 2)}.items():
        put(f"model.visual.{n}", shape)
    if change:
        change(all_)
    names = list(all_)
    step = -(-len(names) // files)
    st_read.write_checkpoint(folder, [{n: all_[n] for n in names[i:i + step]} for i in range(0, len(names), step)], conf)
    return w
