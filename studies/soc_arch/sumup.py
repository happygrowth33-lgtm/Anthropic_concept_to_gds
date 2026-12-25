"""Numbers of the brief from final.json: counts, means, first limits, records, controller, sums, k_share, step tables."""
import json, math, collections, statistics as st
from play import load_models, W0
D = json.loads((W0 / "final.json").read_text()); B = D["base"]
fut = {m["file"] for m in load_models() } - {m["file"] for m in load_models(future=False)}
FR = {"tiles": "tiles that take no time", "vector": "vector tiles that take no time", "HBM": "HBM that takes no time", "link": "link that takes no time", "latency": "no latency"}
print("invented models:", fut)
for c in (8000, 32000, 114400, 294000):
    r = [B[k] for k in B if k.endswith(f"@{c}") and "layer" in B[k] and B[k]["file"] not in fut]
    print(c, "models with experts", len(r), "use >= 0.9:", sum(x["use"] >= .9 for x in r), ">= 0.5:", sum(x["use"] >= .5 for x in r), "median", round(st.median(x["use"] for x in r), 2), "| k", dict(collections.Counter(x["k"] for x in r)), "| waves", dict(collections.Counter(x["waves"] for x in r)))
for c in (8000, 114400):
    lim = collections.Counter(); lim2 = collections.defaultdict(list)
    for k in B:
        if not k.endswith(f"@{c}") or "layer" not in B[k]: continue
        g = {n: D[s][k]["tok_s"] / B[k]["tok_s"] - 1 for n, s in FR.items()}
        b = max(g, key=g.get); 
        if g[b] < .02: b = "flash"
        if B[k]["file"] in fut: continue
        lim[b] += 1; lim2[b].append(B[k]["file"])
    print(c, "what helps most", dict(lim)); print("   ", {a: b for a, b in lim2.items()})
for c in (8000, 32000, 114400, 294000):
    r = [B[k] for k in B if k.endswith(f"@{c}") and "layer" in B[k]]
    a = sorted(x["records"] for x in r); al = sorted(x["all_records"] for x in r)
    busy = sorted((x["all_records"] * 300e-9 / (x["step_ms"] * 1e-3) * 100, x["file"]) for x in r)
    print(c, "records per layer", a[0], a[len(a) // 2], a[-1], "per step", al[0], al[len(al) // 2], al[-1], "MB of table", round(al[0] * 128 / 1e6, 2), round(al[-1] * 128 / 1e6, 2), "busy %", [(round(x, 2), n) for x, n in (busy[0], busy[len(busy) // 2], busy[-1])], "M4", [round(x, 2) for x, n in busy if n == "minimax-m4"])
g = lambda n, c, u=None: 100 * (math.exp(st.mean(math.log(D[n][k]["tok_s"] / B[k]["tok_s"]) for k in D[n] if k.endswith(f"@{c}"))) - 1)
for n in D:
    if n != "base": 
        w = sorted((100 * (D[n][k]["tok_s"] / B[k]["tok_s"] - 1), k) for k in D[n])
        print(f"{n:36s} {g(n, 8000):+6.1f} | {g(n, 114400):+6.1f}   from {w[0][0]:+.1f} {w[0][1]} to {w[-1][0]:+.1f} {w[-1][1]}")
