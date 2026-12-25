"""Section 19 of the brief from final.json (and fb5.json for the model with 2-bit experts): one entry per model, three on a line.   python models5.py"""
import json, collections
from play import load_models, W0
from models_md import S, GROUP, cls, L
D = json.loads((W0 / "final.json").read_text())["base"]; FB = json.loads((W0 / "fb5.json").read_text())["4 bits"]
LIMIT = {"deepseek-v4-flash", "deepseek-v4-pro", "deepseek-v4.1-flash", "glm-5.3-flash", "ling-3.0-flash", "step-5-preview"}                    # a limit in the activation function that today's engine lacks (gpt-oss and others: class n)
SINGLE = {"beam-1.0", "dots3-note", "ergo", "hy3", "inkling-2-mini", "ling-3.0-flash", "longcat-flash", "mistral-large-4", "nemotron-3-ultra", "qwen3.8-flash-next", "step-5-preview"}
SHORT = {"Future A: many small latent experts": "Future A (2,048 small experts)", "Future B: 2-bit experts": "Future B (2-bit experts, run in 4 bits)", "Future C: linear attention everywhere, looped layers": "Future C (loops, linear attention)"}
cells, seen = [], set()
for m in load_models():
    f, n = m["file"], m["model"]["name"]
    get = (lambda c: FB[str(c)]) if f == "two-bit" else (lambda c: D.get(f"{f}@{c}"))
    r = {c: get(c) for c in (8000, 114400, 294000)}
    mark = [x for x in (L[cls.get(n, "expert path only")], "l" if f in LIMIT else "", "s" if f in SINGLE else "") if x]
    seen |= {f} & (LIMIT | SINGLE)
    u = ", ".join("-" if not x else "dense" if "layer" not in x else f"{x['use']:.2f}" for x in r.values())
    t = ", ".join(f"{r[c]['tok_s'] / 1000:.1f}" for c in (8000, 114400) if r[c])
    cells.append((n.startswith("Future"), n.lower(), f"{SHORT.get(n, S.get(n, n))}{' ' + ' '.join(mark) if mark else ''} | {u} | {t}"))
assert seen == LIMIT | SINGLE, (LIMIT | SINGLE) - seen
cells = [c[2] for c in sorted(cells)]
n = (len(cells) + 2) // 3
rows = ["| Model | use of the flash | 1,000 tokens/s | Model | use | 1,000 tokens/s | Model | use | 1,000 tokens/s |", "|---|---|---|---|---|---|---|---|---|"]
for i in range(n):
    row = [cells[j] for j in (i, i + n, i + 2 * n) if j < len(cells)]
    rows.append("| " + " | ".join(row) + " |" + " | | |" * (3 - len(row)))
if __name__ == "__main__":
    print("\n".join(rows))
    print(collections.Counter(cls.get(m["model"]["name"], "expert path only") for m in load_models(future=False)))
