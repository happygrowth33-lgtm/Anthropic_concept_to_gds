"""Section 19 of the brief: one entry per model from table3.json, three entries on a line."""
import json
t = json.load(open("table3.json"))
S = {"Beam-1.0-501B-A23B": "Beam-1.0", "DeepSeek-V3.2": "V3.2", "DeepSeek-V4-Flash": "V4-Flash", "DeepSeek-V4-Pro": "V4-Pro", "DeepSeek-V4.1-Flash": "V4.1-Flash", "Mistral-Large-4-1T-A52B": "Mistral-Large-4", "Muse-Spark-Open-816B-A42B": "Muse-Spark",
     "Nemotron-3-Ultra-550B-A55B": "Nemotron-3-Ultra", "Qwen3-235B-A22B": "Qwen3-235B", "Qwen3.5-397B-A17B": "Qwen3.5-397B", "Qwen3.8-2.4T-A95B": "Qwen3.8-2.4T", "Qwen3.8-Flash-Next-125B-A6B": "Qwen3.8-Flash-Next", "Step-5-Preview": "Step-5"}
GROUP = {"runs as it is": ["MiniMax M4"], "needs wider fields": ["Qwen3.5-397B-A17B", "Qwen3.8-2.4T-A95B", "Qwen3.8-Flash-Next-125B-A6B", "Future A: many small latent experts", "Future C: linear attention everywhere, looped layers"],
         "does not run": ["Kimi-K3", "Kimi-K3.1-Pro", "Inkling-2-Mini", "Inkling-2-Small", "Ergo", "Muse-Spark-Open-816B-A42B", "Nemotron-3-Ultra-550B-A55B", "gpt-oss-120b", "MiniMax-M3", "MiniMax-M3.1-Flash", "LongCat-Flash", "Llama-3.3-70B", "Future B: 2-bit experts"]}
cls = {m: g for g, ms in GROUP.items() for m in ms}
L = {"runs as it is": "", "expert path only": "e", "needs wider fields": "w", "does not run": "n"}
def u(r, c):
    x = r.get(c)
    return "-" if not x else f"{x['use']:.2f}" if "use" in x else "dense"
cells = []
for r in t:
    m = r["model"]
    n = S.get(m, m).replace("Future A: many small latent experts", "Future A (2,048 small experts)").replace("Future B: 2-bit experts", "Future B (2-bit experts)").replace("Future C: linear attention everywhere, looped layers", "Future C (loops, linear attention)")
    k = L[cls.get(m, "expert path only")]
    tok = [f"{r[c]['tok_s'] / 1000:.1f}" for c in ("8000", "114400") if c in r]
    cells.append(f"{n}{' ' + k if k else ''} | {u(r, '8000')}, {u(r, '114400')}, {u(r, '294000')} | {', '.join(tok)}")
if __name__ == "__main__":
    print("| Model | use of the flash | 1,000 tokens/s | Model | use | 1,000 tokens/s | Model | use | 1,000 tokens/s |\n|---|---|---|---|---|---|---|---|---|")
    n = (len(cells) + 2) // 3
    for i in range(n):
        row = [cells[j] for j in (i, i + n, i + 2 * n) if j < len(cells)]
        print("| " + " | ".join(row) + " |" + " | | |" * (3 - len(row)))
    import collections
    print(collections.Counter(cls.get(r["model"], "expert path only") for r in t[:-3]))
