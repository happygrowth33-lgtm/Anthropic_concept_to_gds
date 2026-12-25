"""What the expert engine of one stack must hold and carry for every model: tokens, activation store, choices, load of the chain. With configuration G."""
from final import *
CHOICE = 0
rows = []
for m in models:
    e, q = m["moe"], 1 + m["draft"]["tokens"]
    dig = 1 if e["act"] == "fp4" else 2
    for ctx in (8000, 114400):
        ctx = min(ctx, m["model"]["context"])
        n = max(1, min(128, perf.plan(m, 1, ctx, G)["max_requests"]))
        r = perf.plan(m, n, ctx, G)
        tok = n * q
        some = 1 - 0.75 ** e["choices"]
        store = tok * e["input"] / 16 * 72 * dig / 1e6                      # Mbit, all tokens
        fmt = e.get("weight_run", e["weight"])
        pg, gr, size = perf.pages(m, fmt)
        cyc = size / 16 / 192                                               # cycles of an expert at link rate, one channel
        per = tok * e["choices"] / (e["experts"] + e.get("zero", 0))        # tokens per expert
        load = per * dig * (e["input"] + e["width"] * 1.0) / 16 / cyc       # words of 72 bits per cycle for one stream at link rate
        rows.append((m["file"], ctx, n, tok, round(store, 1), round(store * some, 1), round(per, 1), round(load, 2), round(load * r["util"], 2), e["choices"], e["experts"], tok * e["choices"] / 4, r["util"], round(16 * e["input"] / 16 * dig * 4 + 0)))
print("model, context, requests, tokens, activation store Mbit (all tokens; those with an expert here), tokens per expert, chain words per cycle at link rate, at the real use, choices, experts, choices per stack and layer, use")
for r in sorted(rows, key=lambda r: -r[4]):
    print("%-22s %6d %4d %5d  %6.1f %6.1f   %5.1f   %5.2f %5.2f   %3d %4d %7.0f  %.2f" % r[:13])
print("largest: tokens", max(r[3] for r in rows), "store", max(r[4] for r in rows), "chain at use", max(r[8] for r in rows), "choices per stack", max(r[11] for r in rows))
# what a smaller store costs: tokens limited to what fits
for cap in (37.7, 56.6, 75.5):
    loss = []
    for m in models:
        e, q = m["moe"], 1 + m["draft"]["tokens"]
        dig = 1 if e["act"] == "fp4" else 2
        for ctx in (8000, 114400):
            c = min(ctx, m["model"]["context"])
            n = max(1, min(128, perf.plan(m, 1, c, G)["max_requests"]))
            k = max(1, min(n, int(cap * 1e6 / (q * e["input"] / 16 * 72 * dig))))
            loss.append((perf.plan(m, k, c, G)["tok_s"] / perf.plan(m, n, c, G)["tok_s"], m["file"], ctx, k, n))
    worst = sorted(loss)[:6]
    print(f"store {cap} Mbit: mean {100 * (math.exp(sum(math.log(x[0]) for x in loss) / len(loss)) - 1):+.2f} %; worst", ", ".join(f"{x[1]} {x[2] // 1000}K {x[4]}->{x[3]} requests {100 * x[0] - 100:+.0f} %" for x in worst if x[0] < .995))
