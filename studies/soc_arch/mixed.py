"""Requests of different length in one step (R7): half of them with 8K, half with 114K tokens. A round of attention lasts as long as its longest list. Sorted by length (neighbouring numbers for similar lengths) the rounds of
the two halves add up; not sorted, every round lasts as long as at 114K. Same number of requests in all cases."""
from runs_final import *
B = json.loads(F.read_text())["base"]
s, u, a = [], [], []
for m in ALL:
    k = f"{m['file']}@114400"
    if k not in B: continue
    n, h = B[k]["requests"], {**H, "shares": (B[k].get("k", 1.0),)}
    short, long_ = (best_run(m, c, h, only=[n])["step_ms"] for c in (8000, 114400))
    mean = (short + long_) / 2
    s.append(mean / long_); u.append(long_ / mean)
    a.append((round(long_ / mean, 2), m["file"], n, short, long_))
g = lambda x: math.exp(sum(map(math.log, x)) / len(x))
print(f"{len(a)} models: a step with mixed lengths, not sorted, takes {100 * g(u) - 100:.1f} % longer than sorted (geometric mean); largest:", sorted(a, reverse=True)[:5])
print([x for x in a if x[1] in ("minimax-m4", "deepseek-v4.1-flash", "glm-5.4", "deepseek-v3.2")])
