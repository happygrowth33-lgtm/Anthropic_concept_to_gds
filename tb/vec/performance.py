#!/usr/bin/env python3
"""Cycles per token of the function units and how many of them a package needs.

  python tb/vec/performance.py       reads results/vec_{swiglu,norm,topk,router}.json, writes results/vec_performance.json

Measured are the cycles in the four files: runs of the RTL at full speed. Everything else here is
calculated from them and from the load below. MiniMax M4 on one package with four HBF stacks at
3.072 TB/s each, N = 128 requests x 8 tokens per layer, clock 1 GHz.
"""
import json
import os
from pathlib import Path

RES = Path(os.environ.get("RESULTS", Path(__file__).resolve().parents[2] / "results"))
CLOCK = 1e9
STACKS, EXPERTS, CHOICES = 4, 384, 4
TOKENS = 128 * 8                                            # per layer and package
EXPERT_US = 20.16                                           # one expert from one stack, 16 channels x 192 GB/s
LAYER = EXPERTS / STACKS * EXPERT_US * 1e-6 * CLOCK         # cycles
WINDOWS = {"whole_layer": 1.0, "30_percent": 0.3, "20_percent": 0.2}

swiglu, norm, topk, router = (json.loads((RES / f"vec_{n}.json").read_text()) for n in ("swiglu", "norm", "topk", "router"))


def need(cycles, **more):
    """cycles: one unit doing the work of a layer for the whole package."""
    units = {w: round(cycles / (LAYER * share), 2) for w, share in WINDOWS.items()}
    return dict(cycles_per_layer=round(cycles), units_per_package=units, units_per_stack={w: round(u / STACKS, 2) for w, u in units.items()}, **more)


# ------------------------------------------------------------------ swiglu_q4
word = swiglu["cycles_in"] / swiglu["words"]
per_choice = 5120 / 16 * word                               # one token in one expert
# ---------------------------------------------------------------- norm_rope_q8
rate = {k: v["numbers_per_cycle"] for k, v in norm.items()}
passes = {                                                  # numbers per token and layer, rate measured for this kind of command
    "query heads, 128 x 256": (128 * 256, rate["query_heads"]),
    "key/value vector, 256": (256, rate["key_value"]),
    "index queries, 16 x 128": (16 * 128, rate["index_query"]),
    "index keys, 128, before pooling": (128, rate["index_key"]),
    "layer inputs, 3 x 7,168 (attention, index of a later layer, experts)": (3 * 7168, rate["layer_input"]),
}
norm_token = {k: round(n / v) for k, (n, v) in passes.items()}
plain = 128 * 192 / rate["layer_input"]                     # attention results to E4M3 for the output projection
# ------------------------------------------------------------------ block_topk
per_block = topk["7168_blocks"]["cycles_per_query"] / 7168
context = {"114K tokens": 114688, "294K tokens": 294000, "1M tokens": 1 << 20}

res = {
    "load": dict(clock_ghz=CLOCK / 1e9, stacks=STACKS, tokens_per_layer=TOKENS, layer_us=round(LAYER / CLOCK * 1e6, 1), expert_us=EXPERT_US,
                 tokens_per_expert=round(TOKENS * CHOICES / EXPERTS, 1),
                 note="calculated from the brief: 96 experts per stack and layer at 20.16 us; the windows are the time the unit may take, as a share of a layer"),
    "swiglu_q4": dict(measured=swiglu, cycles_per_token_and_expert=per_choice, share_of_the_time_of_an_average_expert=round(TOKENS * CHOICES / EXPERTS * per_choice / (EXPERT_US * 1e3), 3),
                      **need(TOKENS * CHOICES * per_choice),
                      placed="one per channel, 16 per stack: the sums of a tile are 1,856 wires wide and cannot wait; each is then busy for the share below",
                      busy_with_16_per_stack=round(TOKENS * CHOICES * per_choice / LAYER / STACKS / 16, 4)),
    "norm_rope_q8": dict(measured=norm, cycles_per_token=norm_token, cycles_per_token_total=sum(norm_token.values()), **need(TOKENS * sum(norm_token.values())),
                         with_attention_results_rounded_here_too=dict(cycles_per_token_total=round(sum(norm_token.values()) + plain), **need(TOKENS * (sum(norm_token.values()) + plain)))),
    "block_topk": dict(measured=topk, cycles_per_token_and_block=round(per_block, 4),
                       **{f"context of {k}": need(TOKENS * t / 16 * per_block) for k, t in context.items()},
                       fp4_multipliers_that_feed_one_unit=2 * 8 * 4 * 128,
                       note="two ports x 8 blocks x 4 pooled keys x 128 dimensions per cycle, 64 pe_row_fp4; the index is computed ahead of its layer, so the whole layer may be used"),
    "router_top4": dict(measured=router, cycles_per_token=router["cycles_per_token"], **need(TOKENS * router["cycles_per_token"]),
                        us_from_first_logit_to_last_list_of_a_batch=round((TOKENS * router["cycles_per_token"] + router["last_logit_to_first_list_beat"] + router["list_cycles"]) / 1e3 * 1e9 / CLOCK, 1),
                        placed="one core per package, one expert_lists per stack"),
}
(RES / "vec_performance.json").write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res, indent=1))
