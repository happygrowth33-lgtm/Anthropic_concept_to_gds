#!/usr/bin/env python3
"""From the tensor names of GLM-5.3-Flash to our objects. A name that is not in the table is an error; nothing is ever skipped silently.

  python3 glm_names.py CHECKPOINT            lists what it recognises: run this first on the real files. Needs only model.safetensors.index.json (and
                                             config.json); whatever .safetensors files are there are checked for shapes and dtypes as well
  python3 glm_names.py CHECKPOINT --names    prints every tensor with what it is taken for
  python3 glm_names.py CHECKPOINT --accept REGEX    tensors whose whole name matches may be unknown, or (never for the matrices of routed experts) of another shape or
                                             number type: they are listed as accepted and treated as `not in the image`. mkimage.py and ckimage.py take the same
Exit code 0: every name known, every shape as expected, nothing missing (files that are not there are listed, they do not count as missing).

Where the names come from (read on 2 January 2027; nobody here has seen the real files):
  [t] transformers, models/glm5_next/modeling_glm5_next.py, and conversion_mapping.py, entry "glm5_next", which gives the names in the files of the vendor
      where they differ from those of the module (experts one by one, hc_attn_fn, q_conv1d ..)
  [s] sglang, models/glm5_next.py; [l] llama.cpp, conversion/glm.py class Glm5NextModel, src/models/glm5-next.cpp: both read the vendor's files. The names of
      the draft layer (layers.45: eh_proj, enorm, hnorm, shared_head) come from these two alone, transformers does not build it
  [c] compressed-tensors, compressors/nvfp4/base.py: weight_packed, weight_scale, weight_global_scale, and input_global_scale because the scheme NVFP4 has
      `dynamic = local` activations; converters/fp8block_dequantizer.py: weight_scale_inv, one FP32 per 128 x 128 block, of the FP8 release
Shapes of the vision part: classes Glm5NextVision* of [t] and the vision_config of the checkpoint. Not noticed: a tensor of the vision part that is missing.
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace as NS

import st_read

MATRICES = ("gate", "up", "down")


class UnknownTensor(Exception):
    pass


DEFAULTS = dict(vocab_size=154880, hidden_size=4096, intermediate_size=12288, moe_intermediate_size=2048, num_hidden_layers=45, num_attention_heads=64,
                n_shared_experts=1, n_routed_experts=288, kv_lora_rank=512, q_lora_rank=1536, v_head_dim=256, qk_nope_head_dim=256, qk_rope_head_dim=0,
                index_head_dim=128, index_n_heads=32, index_kpool=16, linear_head_dim=128, linear_num_heads=64, linear_conv_kernel_dim=4, hc_mult=4,
                first_k_dense_replace=3, num_nextn_predict_layers=1)       # configuration_glm5_next.py; the last two from [l]
VISION_DEFAULTS = dict(depth=24, hidden_size=1024, num_heads=16, in_channels=3, patch_size=14, spatial_merge_size=2, temporal_patch_size=2, out_hidden_size=1536,
                       intermediate_size=4096, projection_intermediate_size=10240)      # class Glm5NextVisionConfig


class Model:
    """Shapes of the model: defaults of the configuration class, overwritten by the config.json of the checkpoint."""

    def __init__(self, config=None):
        c = dict(DEFAULTS)
        t = (config or {}).get("text_config") or config or {}
        c.update({k: t[k] for k in DEFAULTS if t.get(k) is not None})
        lin = t.get("linear_attn_config") or {}
        for ours, theirs in (("linear_head_dim", "head_dim"), ("linear_num_heads", "num_heads"), ("linear_conv_kernel_dim", "short_conv_kernel_size")):
            if lin.get(theirs) is not None:
                c[ours] = lin[theirs]
        v = (config or {}).get("vision_config") or {}
        self.v = NS(**{k: d if v.get(k) is None else v[k] for k, d in VISION_DEFAULTS.items()})
        self.c, n = NS(**c), c["num_hidden_layers"]
        kinds = t.get("layer_types") or ["linear_attention" if i % 4 != 3 else "indexed_attention" for i in range(n)]
        self.linear = [k == "linear_attention" for k in kinds]
        mlp = t.get("mlp_layer_types")
        self.dense = [k == "dense" for k in mlp] if mlp else [i < c["first_k_dense_replace"] for i in range(n)]
        if len(self.linear) != n or len(self.dense) != n:
            raise UnknownTensor(f"config.json: {n} layers, but {len(self.linear)} layer_types and {len(self.dense)} mlp_layer_types")
        full = t.get("indexer_types")
        self.indexer = [k != "shared" for k in full] if full else [True] * n
        self.from_config = config is not None
        self.mtp = range(n, n + c["num_nextn_predict_layers"])
        self.expert_layers = [i for i in range(n) if not self.dense[i]]

    def layer(self, i):
        """{name behind "layers.<i>.": (kind, shape)} without the routed experts"""
        c, draft = self.c, i in self.mtp
        D = c.hidden_size
        out = {"input_layernorm.weight": ("norm", (D,)), "post_attention_layernorm.weight": ("norm", (D,))}
        if not draft:
            n = (2 + c.hc_mult) * c.hc_mult
            for p in ("attn", "ffn"):
                out |= {f"hc_{p}_fn": ("hyper", (n, c.hc_mult * D)), f"hc_{p}_base": ("hyper", (n,)), f"hc_{p}_scale": ("hyper", (3,))}
        if not draft and self.linear[i]:
            d, H = c.linear_head_dim, c.linear_num_heads
            q = d * H
            for k, s in dict(q_proj=(q, D), k_proj=(q, D), v_proj=(q, D), b_proj=(H, D), f_a_proj=(d, D), f_b_proj=(q, d), g_a_proj=(d, D), g_b_proj=(q, d),
                             o_proj=(D, q), o_norm=(d,)).items():
                out[f"self_attn.{k}.weight"] = ("attention_linear", s)
            for k in "qkv":
                out[f"self_attn.{k}_conv1d.weight"] = ("attention_linear", (q, 1, c.linear_conv_kernel_dim))
            out |= {"self_attn.dt_bias": ("attention_linear", (q,)), "self_attn.A_log": ("attention_linear", (H,))}
        else:
            H, r = c.num_attention_heads, c.q_lora_rank
            for k, s in dict(q_a_proj=(r, D), q_a_layernorm=(r,), q_b_proj=(H * (c.qk_nope_head_dim + c.qk_rope_head_dim), r),
                             kv_a_proj_with_mqa=(c.kv_lora_rank + c.qk_rope_head_dim, D), kv_a_layernorm=(c.kv_lora_rank,),
                             kv_b_proj=(H * (c.qk_nope_head_dim + c.v_head_dim), c.kv_lora_rank), o_proj=(D, H * c.v_head_dim)).items():
                out[f"self_attn.{k}.weight"] = ("attention_full", s)
            if draft or self.indexer[i]:
                x = c.index_head_dim
                for k, s in {"wq_b.weight": (c.index_n_heads * x, r), "wk.weight": (x, D), "k_norm.weight": (x,), "k_norm.bias": (x,),
                             "weights_proj.weight": (c.index_n_heads, D), "index_kpool_compress_ape": (c.index_kpool, x),
                             "index_kpool_compress_gate": (x, D)}.items():
                    out[f"self_attn.indexer.{k}"] = ("index", s)
        if not draft and self.dense[i]:
            kind, at, w = "ffn", "mlp", c.intermediate_size
        else:
            kind, at, w = "shared_expert", "mlp.shared_experts", c.moe_intermediate_size * c.n_shared_experts
            out |= {"mlp.gate.weight": ("router", (c.n_routed_experts, D)), "mlp.gate.e_score_correction_bias": ("router", (c.n_routed_experts,))}
        out |= {f"{at}.gate_proj.weight": (kind, (w, D)), f"{at}.up_proj.weight": (kind, (w, D)), f"{at}.down_proj.weight": (kind, (D, w))}
        if draft:
            out |= {"eh_proj.weight": ("draft", (D, 2 * D)), "enorm.weight": ("draft", (D,)), "hnorm.weight": ("draft", (D,)),
                    "shared_head.norm.weight": ("draft", (D,))}
        return out

    def vision_shape(self, name):
        """Shape of a tensor of the vision part, name without "model.visual."; None if there is no such tensor."""
        v = self.v
        D, M = v.hidden_size, v.out_hidden_size
        pair = lambda x: tuple(x) if isinstance(x, (list, tuple)) else (x, x)
        linear = {"downsample": (M, D, *pair(v.spatial_merge_size)), "merger.proj": (M, M), "merger.gate_proj": (v.projection_intermediate_size, M),
                  "patch_embed.proj": (D, v.in_channels, pair(v.temporal_patch_size)[0], *pair(v.patch_size)),
                  "merger.up_proj": (v.projection_intermediate_size, M), "merger.down_proj": (M, v.projection_intermediate_size)}
        block = {"attn.qkv": (3 * D, D), "attn.proj": (D, D), "mlp.gate_proj": (v.intermediate_size, D), "mlp.up_proj": (v.intermediate_size, D),
                 "mlp.down_proj": (D, v.intermediate_size)}
        m = re.match(r"^blocks\.(\d+)\.(.+)$", name)
        if m:
            if int(m[1]) >= v.depth:
                return None
            linear, name = block, m[2]
            single = {"norm1.weight": D, "norm2.weight": D, "attn.q_norm.weight": D // v.num_heads, "attn.k_norm.weight": D // v.num_heads}
        else:
            single = {"post_layernorm.weight": D, "merger.post_projection_norm.weight": M, "merger.post_projection_norm.bias": M}
        if name in single:
            return (single[name],)
        at, _, what = name.rpartition(".")
        return None if at not in linear or what not in ("weight", "bias") else linear[at] if what == "weight" else linear[at][:1]

    OPTIONAL = {"embed_tokens.weight": "draft", "shared_head.head.weight": "draft"}        # copies in the draft layer [l]: TENSOR_NOT_REQUIRED

    def expert_shape(self, matrix):
        D, w = self.c.hidden_size, self.c.moe_intermediate_size
        return (D, w) if matrix == "down" else (w, D)


# Names of the module in transformers [t] -> names in the vendor's files. A file written by transformers should carry the vendor's names again; both are taken.
RENAMED = [(re.compile(a), b) for a, b in ((r"^self_attn\.forget_gate\.", "self_attn."), (r"^self_attn\.indexer\.selector\.", "self_attn.indexer."),
                                           (r"^attn_hc\.", "hc_attn_"), (r"^ffn_hc\.", "hc_ffn_"))]
PREFIX = re.compile(r"^model\.(?:language_model\.)?layers\.(\d+)\.(.+)$")
EXPERT = re.compile(r"^mlp\.experts\.(\d+)\.(gate|up|down)_proj\.(.+)$")
FUSED = re.compile(r"^mlp\.experts\.(gate_up|down)_proj$")                  # all experts in one tensor, as transformers holds them in memory
# parameters of a routed expert's matrix: what it is and its shape, from the shape (o, i) of the matrix
PARAMS = {"weight": lambda o, i: (o, i), "weight_scale_inv": lambda o, i: (-(-o // 128), -(-i // 128)), "weight_packed": lambda o, i: (o, i // 2),
          "weight_scale": lambda o, i: (o, i // 16), "weight_global_scale": lambda o, i: (1,), "input_global_scale": lambda o, i: (1,)}
BUILDS = {"nvfp4": {"weight_packed", "weight_scale", "weight_global_scale"}, "fp8": {"weight", "weight_scale_inv"}, "float": {"weight"}}
DTYPE = {("nvfp4", "weight_packed"): ("U8",), ("nvfp4", "weight_scale"): ("F8_E4M3",), ("nvfp4", "weight_global_scale"): ("F32",),
         ("fp8", "weight"): ("F8_E4M3",), ("fp8", "weight_scale_inv"): ("F32",), ("float", "weight"): ("BF16", "F16", "F32")}
ONE = ("weight_global_scale", "input_global_scale")                         # a single number, stored as [1] or as []


def classify(model, name):
    """NS(kind, layer, expert, matrix, param, shape). Raises UnknownTensor."""
    o = NS(kind=None, layer=None, expert=None, matrix=None, param=None, shape=None, name=name)
    c = model.c
    top = {"lm_head.weight": ("head", (c.vocab_size, c.hidden_size)), "embed_tokens.weight": ("embedding", (c.vocab_size, c.hidden_size)),
           "norm.weight": ("norm", (c.hidden_size,))}
    if name.startswith("model.visual."):
        o.kind, o.param, o.shape = "vision", name, model.vision_shape(name[13:])
        if o.shape is None:
            raise UnknownTensor(f"{name}: no such name in the vision part")
        return o
    m = PREFIX.match(name)
    if not m:
        short = re.sub(r"^model\.(language_model\.)?", "", name)
        if short not in top or (short == "lm_head.weight") != (name == short):
            raise UnknownTensor(f"{name}: not in the table")
        o.param, (o.kind, o.shape) = short, top[short]
        return o
    o.layer, rest = int(m[1]), m[2]
    if o.layer >= c.num_hidden_layers and o.layer not in model.mtp:
        raise UnknownTensor(f"{name}: there are {c.num_hidden_layers} layers and {len(model.mtp)} for drafts")
    sparse = o.layer in model.mtp or not model.dense[o.layer]
    e, f = EXPERT.match(rest), FUSED.match(rest)
    if e or f:
        if not sparse:
            raise UnknownTensor(f"{name}: layer {o.layer} should have no experts")
        if f:
            o.kind, o.matrix, o.param = "expert_fused", f[1], "weight"
            (w, d) = model.expert_shape("gate")
            o.shape = (c.n_routed_experts, 2 * w, d) if f[1] == "gate_up" else (c.n_routed_experts, d, w)
            return o
        o.kind, o.expert, o.matrix, o.param = "expert", int(e[1]), e[2], e[3]
        if o.expert >= c.n_routed_experts:
            raise UnknownTensor(f"{name}: there are {c.n_routed_experts} experts")
        if o.param not in PARAMS:
            raise UnknownTensor(f"{name}: parameter {o.param!r} of an expert is not known")
        o.shape = PARAMS[o.param](*model.expert_shape(o.matrix))
        return o
    for a, b in RENAMED:
        rest = a.sub(b, rest)
    table = model.layer(o.layer)
    o.param = rest
    if rest in table:
        o.kind, o.shape = table[rest]
    elif o.layer in model.mtp and rest in model.OPTIONAL:
        o.kind, o.shape = model.OPTIONAL[rest], (c.vocab_size, c.hidden_size)
    elif rest == "self_attn.conv1d.weight" and "self_attn.q_conv1d.weight" in table:       # three in one, in memory [t]
        k, s = table["self_attn.q_conv1d.weight"]
        o.kind, o.shape = k, (3 * s[0], *s[1:])
    elif rest.endswith(".weight_scale_inv") and len(table.get(rest[:-len("_scale_inv")], (0, ()))[1]) == 2:
        k, s = table[rest[:-len("_scale_inv")]]
        o.kind, o.shape = k, PARAMS["weight_scale_inv"](*s)
    else:
        raise UnknownTensor(f"{name}: not in the table of layer {o.layer}")
    return o


class Map:
    """All tensors of a checkpoint by what they are. Nothing is dropped: .unknown and .wrong have to be empty before anything is built from it."""

    def __init__(self, ck, accept=None):
        self.ck, self.model = ck, Model(ck.config())
        self.objects, self.unknown, self.wrong, self.accepted = {}, [], [], []
        self.experts = defaultdict(dict)                        # (layer, expert, matrix) -> {param: tensor name}
        self.fused = defaultdict(dict)                          # layer -> {"gate_up" / "down": tensor name}
        try:
            accept = re.compile(accept) if accept else None
        except re.error as e:
            raise UnknownTensor(f"--accept {accept}: {e}") from None
        seen, every = {}, set(ck.names())
        for name in ck.names():
            try:
                o = classify(self.model, name)
            except UnknownTensor as e:
                if accept and accept.fullmatch(name):
                    self.accepted.append(name)
                    self.objects[name] = NS(kind="accepted", layer=None, expert=None, matrix=None, param=None, shape=None, name=name)
                else:
                    self.unknown.append(str(e))
                continue
            self.objects[name] = o
            t = ck.entry(name)
            wrong = []
            if t and not self.same(o, t):
                wrong.append(f"{name}: shape {list(t.shape)}, expected {list(o.shape)}")
            if t and o.kind not in ("expert", "expert_fused"):  # those of the experts depend on the build, see below
                good = DTYPE["fp8", "weight_scale_inv"] if name.endswith(".weight_scale_inv") else DTYPE["float", "weight"]
                if f"{name}_scale_inv" in every:
                    good = DTYPE["fp8", "weight"]
                if t.dtype not in good:
                    wrong.append(f"{name}: dtype {t.dtype}, expected {' or '.join(good)}")
            if wrong and accept and accept.fullmatch(name) and o.kind not in ("expert", "expert_fused"):
                self.accepted += wrong
            else:
                self.wrong += wrong
            place = (o.layer, o.expert, o.matrix, o.param)
            if place in seen:
                self.wrong.append(f"{name}: the same as {seen[place]}")
            seen[place] = name
            if o.param and o.param.endswith(".weight_scale_inv") and name[:-len("_scale_inv")] not in every:
                self.wrong.append(f"{name}: there is no weight to it")
            if o.kind == "expert":
                self.experts[o.layer, o.expert, o.matrix][o.param] = name
            elif o.kind == "expert_fused":
                self.fused[o.layer][o.matrix] = name
        self.builds = {}
        for key, p in self.experts.items():
            have = set(p) - {"input_global_scale"}
            b = [k for k, v in BUILDS.items() if v == have]
            if len(b) != 1:
                self.wrong.append(f"layer {key[0]} expert {key[1]} {key[2]}: parameters {sorted(p)} belong to no known build")
                continue
            self.builds[key] = b[0]
            for q in p:
                t, good = ck.entry(p[q]), DTYPE["nvfp4", "weight_global_scale"] if q == "input_global_scale" else DTYPE[b[0], q]
                if t and t.dtype not in good:
                    self.wrong.append(f"{t.name}: dtype {t.dtype}, expected {' or '.join(good)}")
        both = sorted({k[0] for k in self.experts} & set(self.fused))
        if both:
            self.wrong.append(f"layers {both}: experts one by one and all in one tensor")
        for l, p in self.fused.items():
            for name in p.values():
                t = ck.entry(name)
                if t and t.dtype not in DTYPE["float", "weight"]:
                    self.wrong.append(f"{name}: dtype {t.dtype}, expected {' or '.join(DTYPE['float', 'weight'])}")
        self.missing = self.find_missing()

    @staticmethod
    def same(o, t):
        """The shape must be the expected one. Only these may have axes of length 1 more or less: single numbers, and of the linear attention the kernels, which are
        known without their middle axis, and the vectors A_log [s] and dt_bias. None of them goes into the image in another way than as one number."""
        if tuple(t.shape) == tuple(o.shape):
            return True
        if o.kind == "expert" and o.param in ONE:
            return all(x == 1 for x in t.shape)
        if o.kind == "attention_linear" and o.param.endswith(("conv1d.weight", ".A_log", ".dt_bias")):
            return [x for x in t.shape if x != 1] == [x for x in o.shape if x != 1]
        return False

    def find_missing(self):
        """What the shapes promise and no name gives."""
        out, have, m = [], defaultdict(set), self.model
        for o in self.objects.values():
            if o.layer is not None and o.kind not in ("expert", "expert_fused"):
                have[o.layer].add(o.param)
        layers = {o.layer for o in self.objects.values() if o.layer is not None}
        out += [f"layer {i}: nothing at all" for i in range(m.c.num_hidden_layers) if i not in layers]
        for i in sorted(layers):
            want = set(m.layer(i))
            if "self_attn.conv1d.weight" in have[i]:
                want -= {f"self_attn.{k}_conv1d.weight" for k in "qkv"}
            out += [f"layer {i}: {p}" for p in sorted(want - have[i])]
            if (i in m.mtp or not m.dense[i]) and set(self.fused.get(i, ())) != {"gate_up", "down"}:
                no = [f"{e}.{k}" for e in range(m.c.n_routed_experts) for k in MATRICES if (i, e, k) not in self.experts]
                if no:
                    out.append(f"layer {i}: {len(no)} expert matrices, {' '.join(no[:3])}{' ..' if len(no) > 3 else ''}")
        kinds = Counter(o.kind for o in self.objects.values() if o.layer is None)
        out += [k for k in ("head", "embedding", "norm") if not kinds[k]]
        return out

    def check(self):
        """Raises if anything in the checkpoint is not understood."""
        bad = self.unknown + self.wrong
        if bad:
            more = f"\n  .. and {len(bad) - 20} more" if len(bad) > 20 else ""
            raise UnknownTensor(f"{len(bad)} tensors are not understood; nothing is built before they are:\n  " + "\n  ".join(bad[:20]) + more)

    def expert_names(self, layer, expert):
        """Tensor names of one routed expert, all matrices; None if a matrix is missing. input_global_scale belongs to the inputs, not to the weights."""
        if layer in self.fused:
            return list(self.fused[layer].values()) if len(self.fused[layer]) == 2 else None
        if any((layer, expert, k) not in self.experts for k in MATRICES):
            return None
        return [n for k in MATRICES for p, n in self.experts[layer, expert, k].items() if p != "input_global_scale"]

    def others(self):
        """Everything that does not go into the flash image, with the scales of the activations."""
        return [n for n, o in self.objects.items() if o.kind not in ("expert", "expert_fused") or o.param == "input_global_scale"]


def report(m, every=False):
    ck, out = m.ck, []
    n = len(ck.names())
    out.append(f"{ck.path}: {n} tensors, {len(ck.files)} files here, {len(ck.absent)} named in the index but not here")
    out.append("shapes from config.json" if m.model.from_config else "no config.json: shapes are the defaults of transformers")
    rows = defaultdict(lambda: [0, 0, Counter(), 0])
    for name, o in m.objects.items():
        k = f"expert, {o.param}" if o.kind == "expert" else o.kind
        t = ck.entry(name)
        rows[k][0] += 1
        if t:
            rows[k][1] += t.nbytes
            rows[k][2][t.dtype] += 1
        else:
            rows[k][3] += 1
        if every:
            out.append(f"  {k:28} layer {'-' if o.layer is None else o.layer:>3}  expert {'-' if o.expert is None else o.expert:>3}  {name}")
    out.append(f"  {'what':28} {'tensors':>8} {'bytes here':>16}  dtypes")
    for k in sorted(rows):
        r = rows[k]
        out.append(f"  {k:28} {r[0]:8} {r[1]:16,}  {' '.join(f'{d}:{c}' for d, c in r[2].most_common())}{f'  ({r[3]} in files that are not here)' if r[3] else ''}")
    by = Counter(m.builds.values())
    layers = sorted({k[0] for k in m.experts} | set(m.fused))
    out.append(f"routed experts in {len(layers)} layers{f' ({layers[0]}..{layers[-1]})' if layers else ''}; number formats: "
               + (", ".join(f"{b} {c} matrices" for b, c in by.items()) or "all experts in one tensor"))
    for title, what in (("UNKNOWN NAMES", m.unknown), ("WRONG", m.wrong), ("MISSING", m.missing), ("accepted by hand", m.accepted)):
        if what:
            out.append(f"{title}: {len(what)}")
            out += [f"  {x}" for x in (what if every else what[:40])] + ([f"  .. and {len(what) - 40} more (--names shows all)"] if len(what) > 40 and not every else [])
    good = not (m.unknown or m.wrong or m.missing)
    out.append("RESULT: everything is known" if good else "RESULT: NOT UNDERSTOOD, please send this text back")
    return good, "\n".join(out)


def index_only(path):
    """A Checkpoint for a folder that has nothing but the index (or for the index file itself)."""
    path = Path(path)
    return st_read.Checkpoint(path.parent if path.name.endswith(".index.json") else path)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("checkpoint")
    args.add_argument("--names", action="store_true")
    args.add_argument("--accept", metavar="REGEX")
    args = args.parse_args()
    try:
        good, text = report(Map(index_only(args.checkpoint), args.accept), args.names)
    except (st_read.FormatError, UnknownTensor, json.JSONDecodeError, KeyError) as e:
        sys.exit(f"ERROR: {type(e).__name__}: {e}")
    print(text)
    sys.exit(0 if good else 1)
