"""Jobs that one cluster controller posts, for every model: attention jobs of 128 rows, one job per matrix, tile and 128 tokens, a scan is one job per tile and request. 8 clusters of 22 attention tiles."""
from final import *
OPS = 14                                                                # vector and norm jobs per layer and vector tile group, assumed as in the processor study
out = []
for m in models:
    q = 1 + m["draft"]["tokens"]
    ops, sch = mf.expand(m), mf.runs(m)
    for ctx in (8000, 114400):
        c = min(ctx, m["model"]["context"])
        n = max(1, min(128, perf.plan(m, 1, c, G)["max_requests"]))
        r = perf.plan(m, n, c, G)
        tok, jobs, waits = n * q, 0, 0
        for k in sch:
            o = ops[k]
            groups = max(1, math.ceil(tok / 8 / 128))
            jobs += sum(math.ceil(t["heads"] * tok / 128 / 8) for t in o["attend"]) + len(o["matrix"]) * 22 * groups + sum(max(22, math.ceil(n / 8)) for t in o["scan"]) + len(o["state"]) * 22 + OPS * 2
        us = r["step_ms"] * 1e3
        gap = max(.05, r["att_share"] * r["util"])
        out.append((jobs / us, jobs / us / gap, m["file"], ctx, jobs / len(sch), us / len(sch), r["util"]))
CPJ = 55                                                                # cycles per job: 29 instructions (measured, compiled), five register accesses; 110 ns at 600 MHz = 66, at 500 MHz about 60
for name, i in (("mean over the step", 0), ("inside the gap", 1)):
    print(name)
    for x in sorted(out, key=lambda x: -x[i])[:8]:
        print(f"   {x[2]:22s} {x[3]:6d}: {x[i]:5.2f} jobs per us and controller, {x[4]:5.0f} jobs per layer, layer {x[5]:6.1f} us; load at 60 cycles of 500 MHz {x[i] * 60 / 500 * 100:4.0f} %, at 300 instructions {x[i] * 330 / 500 * 100:4.0f} %")
for f in ("minimax-m4", "deepseek-v4.1-flash"):
    for x in out:
        if x[2] == f:
            print(f, x[3], f"jobs per layer {x[4]:.0f}, mean load {x[0] * 12:.1f} %, in the gap {x[1] * 12:.1f} %")
