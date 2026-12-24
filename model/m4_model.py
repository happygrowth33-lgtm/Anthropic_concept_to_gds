#!/usr/bin/env python3
"""MiniMax M4 on one package: HBF streams all experts, HBM hides the attention gaps.

  python model/m4_model.py            table of design points, results/m4_model.json
  python model/m4_model.py --check    the channel model against the RTL runs in results/m4_*.json

Two parts:
  channel()  one HBF channel over a list of layers, in time steps (channel.c). The same
             rules as rtl/weight_stage.sv: a group of weights whose tokens are there goes
             to tile A at link rate, any other group goes to an HBM ring and from there
             to tile B. Writes for the layer in work go before reads, writes for a later
             layer wait for the reads of the older one.
  package()  turns requests, stacks and FP8 rate into the gaps channel() needs and
             returns step time, tokens per second and what HBM has to deliver.

Units: bytes, microseconds. 1 GB/s = 1e3 B/us, 1 TB/s = 1e6 B/us, 1 PFLOPS = 1e9 FLOP/us.
Every number about M4 is from arXiv 2612.11484 or 2612.09588 unless marked otherwise.
"""
import ctypes
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# ------------------------------------------------------------------------- M4
LAYERS, DENSE = 64, 4                    # MoE layers, dense layers in front of them
EXPERTS, TOPK = 384, 4
HIDDEN, INTER = 7168, 5120
QTOK = 8                                 # tokens a request computes per step: 1 + 7 drafted
ACCEPT = 4.16                            # tokens a step yields per request (MFlashKV, 7 drafted)
EXPERT_W = 3 * HIDDEN * INTER            # weights
EXPERT_B = 15120 * 4096                  # bytes in FP4 with one 8-bit scale per 16 (derived)
MODEL_B = LAYERS * EXPERTS * EXPERT_B
ATT_MACS = 554e6                         # FP8 MACs per token and layer that hold up the experts: attention path (derived)
SHARED_MACS = 110.1e6                    # shared expert, runs next to the routed ones (derived)
ATT_W = 541.3e6                          # bytes of fixed weights read per MoE layer (derived)
ATT_REQ = 7.6e6                          # bytes of index, KV and activations per request and layer, 114K tokens (derived)
FIXED_W = 37.8e9                         # weights that stay in HBM (derived, draft model not included)
KV_REQ = 544e6                           # HBM KV pool per request at the 32K quota
DRAFT_LAYERS = 5                         # layers of the draft model; its width is not published, M4's is assumed

# ------------------------------------------------------------------- the parts
CH = 16                                  # channels per HBF stack
LINK = 192e3                             # B/us per channel, Speed Grade 3
TILE = 256e3                             # B/us, what one FP4 tile takes at 1 GHz
ROWS = 32                                # tokens per tile and pass
PAGE = 4 * 4096                          # one page on each of the four lanes
GU_PAGES, D_PAGES = 158, 79              # an expert on one channel: gate+up, down
GU_GRPS, D_GRPS = 20, 14
SRAM = 64 * PAGE                         # page buffers of the four lanes


def library():
    """model/channel.c as a shared library, built when it is missing or older than the source."""
    src, lib = ROOT / "model/channel.c", ROOT / "build/model/channel.so"
    if not lib.exists() or lib.stat().st_mtime < src.stat().st_mtime:
        lib.parent.mkdir(parents=True, exist_ok=True)
        tmp = lib.with_suffix(f".{os.getpid()}")
        subprocess.run([os.environ.get("CC", "cc"), "-O2", "-shared", "-fPIC", "-o", tmp, src], check=True)
        tmp.replace(lib)
    return ctypes.CDLL(str(lib))


LIB = library()
SIZE = (GU_PAGES * PAGE, D_PAGES * PAGE)                            # bytes of the two parts of an expert


def channel(gaps, experts, stage=True, hbm=205e3, ring=8.4e6, link=LINK, tr=2.0, gather=1.0, dt=0.5, warm=0, yields=True, size=SIZE, grps=(GU_GRPS, D_GRPS)):
    """gaps[L]: time between the last result of layer L-1 and the first token of layer L.

    Returns time per layer, share of the link used, ring space used, bytes through the ring.
    The first `warm` layers are left out of the average. yields=False is the rule of the first
    version, writes before reads in every case: a slow HBM then never empties the ring.
    """
    d = ctypes.c_double
    out = (d * 4)()
    buf_cap = SRAM - link * tr                                      # pages on their way occupy slots too
    if LIB.channel((d * len(gaps))(*gaps), len(gaps), experts, (d * 2)(*size), (d * 2)(*(s / g for s, g in zip(size, grps))), int(stage), int(yields),
                   d(hbm), d(ring), d(link), d(TILE), d(buf_cap), d(gather), d(dt), warm, out):
        raise RuntimeError("no progress")
    return dict(zip(("layer_us", "util", "ring", "staged"), out))


def package(n=128, stacks=4, f8=2.5, hbm=19.2, ring=0.5, stage=True, link=LINK, dt=2.0):
    """n requests, f8 effective PFLOPS of FP8, hbm TB/s for the whole package, ring as a share of a layer."""
    experts = EXPERTS // stacks                                     # per layer and stack
    t_layer = experts * (GU_PAGES + D_PAGES) * PAGE / link
    comp = n * QTOK * 2 * ATT_MACS / (f8 * 1e9)
    traffic = ATT_W + n * ATT_REQ
    channels = stacks * CH
    att = max(comp, traffic / (0.5 * hbm * 1e6)) + 10               # never more than half of HBM for attention
    share = min((hbm * 1e6 - traffic / att) / channels, 2 * TILE)
    first = att * (1 + DENSE + DRAFT_LAYERS)                        # once per step: draft, dense layers, first MoE layer
    gaps = ([first] + [att] * (LAYERS - 1)) * 2                      # the first step warms up, the second one counts
    r = channel(gaps, experts, stage, hbm=share, ring=ring * t_layer * link, link=link, dt=dt, warm=LAYERS)
    step = r["layer_us"] * LAYERS
    rate = ACCEPT / (step * 1e-6)
    return dict(requests=n, stacks=stacks, f8_pflops=f8, hbm_tbs=hbm, stage=stage, link_gbs=link / 1e3,
                layer_us=round(t_layer, 1), att_share=round(att / t_layer, 3), util=round(r["util"], 3),
                stack_tbs=round(r["util"] * link * CH / 1e6, 2), step_ms=round(step / 1e3, 1),
                tok_s_user=round(rate, 1), tok_s=round(rate * n), ring_gb=round(r["ring"] * channels / 1e9, 1),
                staged=round(r["staged"], 3), hbm_ch_gbs=round(share / 1e3),
                hbm_gb=round((FIXED_W + n * KV_REQ + r["ring"] * channels) / 1e9),
                tok_per_expert=round(n * QTOK * TOPK / EXPERTS, 1),
                fp4_pflops=round(n * QTOK * LAYERS * TOPK * EXPERT_W * 2 / step / 1e9, 3),
                fp8_pflops=round(n * QTOK * 2 * ((LAYERS + DENSE) * ATT_MACS + LAYERS * SHARED_MACS) / step / 1e9, 3))


def check():
    """The channel model on the cases that were run in RTL."""
    worst = 0
    for f in sorted((ROOT / "results").glob("m4_ROWS2*.json")):
        for r in json.loads(f.read_text()):
            if r["tr_blk"] or r["tr_ns"] * 192 / 4096 > r["planes"]:
                continue                                            # NAND conditions the model does not have
            ring = r.get("ring_mb", 8.39) * 1e6
            gap = r["att"] * r["layer_us"]
            m = channel([r.get("first", 0) * r["layer_us"]] + [gap] * (r["layers"] - 1), r["experts"], bool(r["stage"]),
                        r["hbm_gbs"] * 1e3, ring, tr=r["tr_ns"] / 1e3, yields="oldrule" not in f.stem)
            got = m["util"] * 192
            worst = max(worst, abs(got / r["hbf_gbs"] - 1))
            print(f"{r['case']:28s} RTL {r['hbf_gbs']:6.1f}  model {got:6.1f} GB/s   through HBM {r['staged_share']:.3f} {m['staged']:.3f}")
    print(f"largest difference {100 * worst:.1f} %")
    return worst


POINTS = [dict(n=n) for n in (32, 64, 128, 192, 256)] + [dict(n=n, stage=False) for n in (32, 128, 256)] + \
         [dict(n=128, f8=f) for f in (0.5, 1.0, 1.5, 5.0)] + [dict(n=128, hbm=h) for h in (9.6, 14.4)] + \
         [dict(n=256, hbm=h) for h in (9.6, 14.4)] + [dict(n=128, stacks=s) for s in (3, 6, 8)] + \
         [dict(n=128, link=x * 1e6 / 16) for x in (1.40, 1.6, 2.80)]


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(check() > 0.03)
    rows = [package(**kw) for kw in POINTS]
    keys = ("requests", "stacks", "f8_pflops", "hbm_tbs", "stage", "link_gbs", "att_share", "util", "stack_tbs", "step_ms",
            "tok_s_user", "tok_s", "ring_gb", "hbm_gb", "hbm_ch_gbs", "fp4_pflops", "fp8_pflops")
    print(" ".join(f"{k:>10s}" for k in keys))
    for r in rows:
        print(" ".join(f"{str(r[k]):>10s}" for k in keys))
    (ROOT / "results/m4_model.json").write_text("[" + ",\n ".join(json.dumps(r) for r in rows) + "]\n")
