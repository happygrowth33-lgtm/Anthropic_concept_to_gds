#!/usr/bin/env python3
"""Which open mixture-of-experts models fit on the package, and how fast HBF alone would let them run.

  python model/open_models.py      table, results/open_models.json

Shapes are the published ones; sizes follow from them and are compared with the published
checkpoint size. Every step streams all routed experts once, as for MiniMax M4, so
steps/s = stacks x 3.072 TB/s / bytes of all routed experts. That is a ceiling: attention,
HBM capacity and compute are only in model/package_model.py, and only for the two models there.

rtl_gbs: read rate of one channel with experts of this shape in the RTL (random weights, every result exact), when the tokens
of a layer come 23.5 % of a layer late: with the HBM ring and without. Command, for example for DeepSeek-V4-Pro:
  PACK=48 NAME=open_v4pro MODEL=v4pro ATT=0,0.235 RING=0.5 LAYERS=4 EXPERTS=12 python tb/run.py m4 ROWS=2 HA_W=17 MEM_LG=21
"fits": the engine around the tiles, still being designed, has fields for 8 choices per token and 512 experts per layer.
"""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STACK_GB, STACK_TBS, STACKS = 512 * 2**30 / 1e9, 3.072, 4
MX, NV = 4 + 8 / 32, 4 + 8 / 16          # bits per weight: one 8-bit scale for 32 or for 16 weights

# name, MoE layers, routed experts, used per token, weights of an expert, bits per weight, checkpoint GB,
# who made the 4-bit experts ("own": the vendor's own checkpoint), extra GB kept in HBF, source of the shape, name in tb/m4.py
MODELS = [
    ("gpt-oss-120b", 36, 128, 4, 3 * 2880 * 2880, MX, 65.3, "own", 0, "https://arxiv.org/abs/2508.10925", "gptoss"),
    ("DeepSeek-V4-Flash", 43, 256, 6, 3 * 4096 * 2048, MX, 167, "own", 0, "https://arxiv.org/abs/2606.19348", "v4flash"),
    ("Qwen3.5-397B-A17B", 60, 512, 10, 3 * 4096 * 1024, MX, 239.1, "AMD", 0, "https://arxiv.org/abs/2609.04575", "qwen35"),
    ("DeepSeek-V4.1-Flash", 40, 384, 6, 3 * 5120 * 2304, MX, 510.3, "own", 209.7, "https://arxiv.org/abs/2609.19969", "v41f"),
    ("GLM-5.3", 75, 256, 8, 3 * 6144 * 2048, MX, None, "calculated", 0, "https://arxiv.org/abs/2602.15763", "glm5"),
    ("Kimi-K2.7-Code", 60, 384, 8, 3 * 7168 * 2048, MX, 557, "AMD", 0, "https://arxiv.org/abs/2507.20534", "k2"),
    ("DeepSeek-V4-Pro", 61, 384, 6, 3 * 7168 * 3072, MX, 893, "own", 0, "https://arxiv.org/abs/2606.19348", "v4pro"),
    ("Kimi-K3", 92, 896, 16, 3 * 3584 * 3072, MX, 1560, "own", 0, "https://arxiv.org/abs/2607.24653", "k3"),
    ("MiniMax M4", 64, 384, 4, 3 * 7168 * 5120, NV, None, "own", 0, "https://arxiv.org/abs/2612.11484", "m4"),
]


def rtl(key):
    """GB/s of a channel with tokens 23.5 % of a layer late: (through the HBM ring, without it)."""
    for f in (ROOT / "results").glob(f"m4_*_open_{key}.json"):
        got = {r["stage"]: r["hbf_gbs"] for r in json.loads(f.read_text()) if r["att"] == 0.235}
        return got[1], got[0]
    return None, None


def row(name, layers, experts, topk, weights, bits, ckpt, by, extra, url, key):
    b = weights * bits / 8
    routed = layers * experts * b / 1e9
    step = routed / (STACKS * STACK_TBS * 1e3)
    return dict(name=name, layers=layers, experts=experts, topk=topk, expert_mb=round(b / 1e6, 2), routed_gb=round(routed, 1), checkpoint_gb=ckpt, fp4_by=by,
                stacks=math.ceil((routed + extra) / STACK_GB), step_ms=round(step * 1e3, 1), steps_s=round(1 / step, 1),
                # tokens in a step at which streaming everything reads no more than fetching each routed expert once per token
                even=round(experts / topk), rtl_gbs=rtl(key)[0], rtl_no_hbm_gbs=rtl(key)[1],
                fits=" and ".join([f"{topk} choices per token, 8 fit"] * (topk > 8) + [f"{experts} experts per layer, 512 fit"] * (experts > 512)) or "yes", url=url)


if __name__ == "__main__":
    rows = [row(*m) for m in MODELS]
    for r in rows:
        if r["checkpoint_gb"]:
            assert r["routed_gb"] < r["checkpoint_gb"], r["name"]
        print(f"{r['name']:22s} experts {r['routed_gb']:7.1f} GB of {r['checkpoint_gb'] or '-':>6}  stacks {r['stacks']}  step {r['step_ms']:6.1f} ms = {r['steps_s']:5.1f} steps/s  RTL {r['rtl_gbs']} GB/s, without HBM {r['rtl_no_hbm_gbs']}  {r['fits']}")
    (ROOT / "results/open_models.json").write_text("[" + ",\n ".join(json.dumps(r, ensure_ascii=False) for r in rows) + "]\n")
