#!/usr/bin/env python3
"""What the circuits of today cannot do for a model. Writes fit.json.

Limits read in the source, 2026-12-25: rtl/engine/eng_pkg.sv (choices 8, experts 512, 128 on a stack, 1,024 tokens, 8,192 inputs), rtl/pe_row_fp4.sv (E2M1 x E2M1, E4M3 scale per 16),
rtl/mac_tile_fp4.sv (scale per 32 by recoding), rtl/vec/router_top4.sv (4 choices, sigmoid + bias, normalised), rtl/vec/swiglu_q4.sv (SiLU, no limits, FP4 out),
rtl/vec/block_topk.sv (16 heads, 4 keys a block, largest product, 128 of 65,536 blocks), rtl/attn/attn_pkg.sv, attn_seq.sv (one stored vector of 256 numbers a token, value 192, blocks of 16 tokens),
rtl/hbm/hbm_ctrl.sv (port K reads whole 4 KiB blocks)."""
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import modelfile as mf                                                  # noqa: E402

PROPOSED = dict(choices=32, experts=2048, stack=512)


def needs(m):
    e, need, note = m.get("moe"), {}, []
    if e:
        n = e["choices"]
        if n != 4:
            need["router: number of choices other than 4"] = n
        if e["router"] != "sigmoid" or not e.get("router_norm") or e.get("router_scale", 1.0) != 1.0 or not e.get("router_bias"):
            need["router: other score than sigmoid + bias, normalised"] = f"{e['router']}, bias {e.get('router_bias')}, norm {e.get('router_norm')}, scale {e.get('router_scale', 1.0)}"
        if n > 8:
            need["engine: more than 8 choices"] = n
        if e["experts"] > 512:
            need["engine: more than 512 experts"] = e["experts"]
        if e.get("zero"):
            need["engine: choices without weights"] = e["zero"]
        if not e.get("gated", True):
            need["engine: experts without a gate"] = True
        if e["function"] != "silu" or e.get("limit"):
            need["engine: other function than SiLU x up"] = f"{e['function']}, limit {e.get('limit', '-')}"
        if e.get("expert_norm"):
            need["engine: a norm of every expert's result"] = True
        if e["act"] != "fp4":
            need["engine: 8-bit activations"] = e["act"] + (", a build with 4-bit activations is published" if e.get("build_fp4") else "")
        if any(L.get("moe") for L in m["layer"].values()):
            need["engine: experts of some layers in 8 bits"] = True
        if e["weight"] not in ("fp4_16", "fp4_32") and e.get("weight_run"):
            note.append(f"experts released in {e['weight']}, a {e['weight_run']} build is run")
        if e["weight"] == "fp2_32":
            need["engine: 2-bit weights"] = True
        if e["input"] % 512 or e["width"] % 256:
            note.append(f"expert {e['input']} x {e['width']} is padded to {math.ceil(e['input'] / 512) * 512} x {math.ceil(e['width'] / 256) * 256}")
    types = {k: L for k, L in m["layer"].items()}
    for L in types.values():
        a, x = L.get("attention"), L.get("index")
        if not a:
            continue
        if a["kind"] in ("delta", "mamba2"):
            need["attention: linear, a state per request"] = a["kind"]
            continue
        size = {"gqa": lambda: (a["dim"], a.get("value", a["dim"])), "mla": lambda: (a["kv_rank"] + a["rope"], a["kv_rank"]), "shared": lambda: (a["key"], a["value"])}[a["kind"]]()
        if size != (256, 192):
            need["attention: other key and value sizes than 256 and 192"] = f"{size[0]}/{size[1]}"
        if a.get("kv", 1) > 1:
            need["attention: several key/value heads"] = a["kv"]
        if any(r["from"] != "select" or r.get("unit") != 16 for r in a["reads"]):
            need["attention: entries that are not blocks of 16 tokens"] = ", ".join(sorted({f"{r['from']} {r.get('count', '')}".strip() for r in a["reads"]}))
        size_b = a.get("stored", size[0] if a["kind"] == "mla" else a.get("kv", 1) * sum(size)) * mf.BYTES[m["formats"]["kv"]]
        for r in a["reads"]:
            piece = r.get("unit", 1) * r.get("bytes", size_b)
            if r["from"] == "select" and piece % 4096:
                need["memory: chosen pieces that are not whole 4 KiB blocks"] = max(need.get("memory: chosen pieces that are not whole 4 KiB blocks", 0), round(piece))
        if a.get("sink") or a.get("bias"):
            need["attention: sink or bias in the softmax"] = "sink" if a.get("sink") else "bias"
        if x and not (x["heads"] == 16 and x["dim"] == 128 and x["unit"] == 16 and x.get("score") == "max" and x["top"] <= 128):
            need["index: other form than M4's"] = f"{x['heads']} x {x['dim']}, key per {x.get('every', 1)}, top {x['top']} of {x.get('unit', 1)} tokens"
    if any(L.get("attention", {}).get("gate") for L in types.values()):
        need["vector: gates on the attention output"] = True
    r = m.get("residual", {}).get("kind")
    if r:
        need["vector: residual streams, gates or blocks"] = r
    if m.get("table"):
        need["table lookups in flash"] = m["table"]["lookups"]
    if m["formats"].get("attention", "bf16") != "fp8":
        note.append("attention scores in BF16 in the maker's or common engines")
    left = []
    if e and (e["choices"] > PROPOSED["choices"] or e["experts"] > PROPOSED["experts"]):
        left.append("choices or experts")
    return dict(model=m["model"]["name"], missing_today=need, notes=note, beyond_proposed=left)


if __name__ == "__main__":
    models = [mf.load(f) for f in sorted((HERE / "models").glob("*.toml"))]
    out = [needs(m) for m in models]
    count = {}
    for r in out:
        for k in r["missing_today"]:
            count.setdefault(k, []).append(r["model"])
    moe = sum("moe" in m for m in models)
    (HERE / "fit.json").write_text(json.dumps(dict(models=out, needed_by={k: v for k, v in sorted(count.items(), key=lambda x: -len(x[1]))}), indent=1))
    print(f"{moe} models with experts, {len(models) - moe} dense")
    for k, v in sorted(count.items(), key=lambda x: -len(x[1])):
        print(f"{len(v):3d}  {k:62s} {'' if len(v) > 9 else ', '.join(v)}")
    print()
    for r in out:
        print(f"{r['model']:30s} {len(r['missing_today']):2d} missing; {'; '.join(r['notes'])}")
