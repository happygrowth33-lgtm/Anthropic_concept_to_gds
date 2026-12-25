"""Lines of the memory plane with the final data flow: share of the gap in which the busiest lines carry a packet (256 bytes per cycle at 1 GHz).
Per die and layer, n tokens in the package. Reads: column first, then the row of the target. Writes: column to row 7 (ports of half 0) or 9 (half 1), along it, then out along the column. To the other die: over rows 7, 8, 9 to the bridge."""
from design import *
import json
tab = {r["file"]: r for r in json.loads((W / "table3.json").read_text())}
rows, wr = [], []
for m in models:
    ops, sch, q = mf.expand(m), mf.runs(m), 1 + m["draft"]["tokens"]
    L = sum(ops[k]["experts"] for k in sch)
    for ctx in ("8000", "114400"):
        t = tab[m["file"]].get(ctx)
        if not t:
            continue
        n = t["requests"] * q
        c = int(ctx)
        f = [sum(flows(m, ops[k])[i] for k in sch) / L for i in range(4)]
        e = [sum(extra(m, ops[k])[i] for k in sch) / L for i in range(3)]
        I, O, Q, V = f
        V = V if gated(m) else 0
        res, sums, kv = e
        mf.cost = design()
        mf.cost.n = t["requests"]
        x = [mf.cost(ops[k], m, c, q, streams=4, grain="pair") for k in sch]
        weights = sum(y["weights"] for y in x) / L
        r = perf.plan(m, t["requests"], c, D)
        gap = max(20.0, r["att_share"] * r["layer_us"]) * 1e3            # ns
        kvread = t["requests"] * sum(base(ops[k], m, c, q, grain="pair")["blocks"] + base(ops[k], m, c, q)["read"] - (mf.expert_traffic(m) * q if ops[k]["experts"] else 0) for k in sch) / L
        own = n / 2 * (I + O / 2 + Q + V + res / 2)
        vec = n / 2 * (O + V + res / 2 + sums / 2)
        far = min(n / 2 * (I + O / 2), LINK * gap / 1e3)
        opr = n * I + n / 2 * Q
        blk = weights / 2 + kvread / 2
        oI, oO = min(1, LINK * gap / 1e3 / (n / 2 * (I + O / 2))) * n / 2 * I, min(1, LINK * gap / 1e3 / (n / 2 * (I + O / 2))) * n / 4 * O     # far out: from vector tiles in row 8, from attention tiles in rows 7 and 9
        q7 = lambda e: own / 2 * e * (8 - e) / 64                       # writes to the ports of one half, over the line behind column e
        r8 = lambda e: vec * e * (8 - e) / 64                           # reads of the vector tiles
        mid = max(max(oI * e / 8 + r8(e) for e in range(1, 8)), oI, *(vec * e * (8 - e) / 64 for e in range(1, 8))) / 256 / gap            # row 8
        end = max(max(q7(e) + oO / 2 * e / 8 for e in range(1, 9)), max(q7(e) + (oI + oO) / 2 * (9 - e) / 8 * 0 + (oI + oO) / 2 * e / 8 for e in range(1, 9))) / 256 / gap          # rows 7 and 9: out to the east, in to the west
        col = max((n * O / 8 + n / 4 * V) / 8 + vec / 2 / 8 + n * I / 2 / 8, (own / 2 + n * I / 2) / 8) / 256 / gap                           # between the port rows and row 8, one direction
        port = (blk + opr + vec) / 32 / 256 / gap
        vt = max(vec, n / 2 * (2 * I + Q + res / 2)) / 8 / 256 / gap
        act = n * m["moe"]["input"] * .5625 * (1 if m["moe"]["act"] == "fp4" else 2) / 64 / gap
        layer = r["layer_us"] / r["util"] * 1e3
        s2 = n * sums / 2 / 4 / 64 / layer * 2                          # packets of 64 bytes from both engine adapters of a die
        wr.append((own / 32 / gap, (own + min(n / 2 * (I + O / 2), LINK * gap / 1e3)) / 32 / gap, n / 2 * (res / 2 + kv) / 32 / gap, m["file"], ctx))
        rows.append((mid, end, col, port, vt, act, s2, m["file"], ctx, n, gap / 1e3))
names = ("row 8", "rows 7 and 9", "columns at row 8", "port out", "vector tile port", "activations", "sums")
print("model, context, tokens, gap us |", ", ".join(names))
seen = set()
for i in range(7):
    for x in sorted(rows, key=lambda x: -x[i])[:3]:
        if x[7:9] not in seen:
            seen.add(x[7:9])
            print(f"{x[7]:22s} {x[8]:>6s} {x[9]:5d} {x[10]:6.0f} |", "  ".join(f"{v:.2f}" for v in x[:7]))
print("largest:", ", ".join(f"{n} {max(x[i] for x in rows):.2f}" for i, n in enumerate(names)))
for f in ("minimax-m4", "deepseek-v4.1-flash"):
    for x in rows:
        if x[7] == f:
            print(f"{x[7]:22s} {x[8]:>6s} {x[9]:5d} {x[10]:6.0f} |", "  ".join(f"{v:.2f}" for v in x[:7]))

print("writes per port, GB/s: all, with those of the other die, residual streams and new KV only (what stays in HBM)")
for i in range(3):
    print("  ", [(f"{x[i]:.1f}", x[3], x[4]) for x in sorted(wr, key=lambda x: -x[i])[:4]])
