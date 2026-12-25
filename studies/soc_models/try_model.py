#!/usr/bin/env python3
"""One model description, one answer: python try_model.py models/glm-5.4.toml [more files]

Prints size and memory, what today's circuits lack, the use of the flash bandwidth at four context lengths on the planned and on the proposed chip, what limits it,
and the number of drafted tokens the firmware should choose. For a new architecture: copy a file of models/, change it, run this."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fit                                                              # noqa: E402
import modelfile as mf                                                  # noqa: E402
import perf                                                             # noqa: E402
import robust                                                           # noqa: E402

for name in sys.argv[1:]:
    m = mf.load(name)
    t, need = mf.totals(m), fit.needs(m)
    print(f"{m['model']['name']}: {t['total_b']:.1f} billion weights, {t['active_b']:.1f} active; {t['layers']} layers, run {t['runs']} times; keys and values {t['kv']:,.0f} bytes per token, {(t['once'] + t['state']) / 1e6:.0f} MB per request")
    print("  today's circuits lack:", "; ".join(f"{k.split(': ', 1)[-1]} ({v})" if v is not True else k.split(": ", 1)[-1] for k, v in need["missing_today"].items()) or "nothing")
    print("  beyond the proposed limits:", ", ".join(need["beyond_proposed"]) or "nothing")
    if "moe" not in m:
        r = perf.plan(m, max(1, min(128, perf.plan(m, 1, 114400)["max_requests"])), hw=robust.proposal(m))   # no ring: attention has HBM alone
        print(f"  no experts: the flash stands still; {r['requests']} requests at 114K tokens, step {r['step_ms']} ms, {r['tok_s']:,} tokens/s")
        continue
    x = perf.plan(m, 1, 8000)
    print(f"  experts: {x['layer_gb']} GB per layer, {x['layer_us']} us of the stream, {x['hbf_gb']} of {perf.HW['hbf_gb']:.0f} GB of flash")
    for ctx in robust.CTX:
        if ctx > m["model"]["context"]:
            continue
        for part, hw in (("planned", {}), ("proposed", robust.proposal(m))):
            n = max(1, min(128, perf.plan(m, 1, ctx, hw)["max_requests"]))
            r = perf.plan(m, n, ctx, hw)
            limit, _ = perf.first_limit(lambda h: perf.plan(m, n, ctx, {**hw, **h})["util"], r["util"])
            print(f"  {ctx // 1000:4d}K tokens, {part:8s}: {n:3d} requests, use {r['util']:.2f} (gap {r['att_share']:.2f} of a layer, {r['tok_per_expert']} tokens per expert, {r['ratio']} blocking per routed product, {r['hbm_ratio']} HBM byte per expert byte), "
                  f"first limit {limit}, {r['tok_s_user']} tokens/s per user, {r['tok_s']:,} in all; 0.9 up to {perf.most(m, ctx, hw)[1]} requests")
        b = robust.best_depth(m, ctx)
        print(f"              best number of drafted tokens {b['depth']} (file: {m['draft']['tokens']})")
