"""The new limits taken out must give the numbers of the run before (old/final_1125.json)."""
import json, play
from play import W0, load_models
src = (W0 / "play.py").read_text()
a = ', *(tok / 2 * (inp * i * (8 - i) / 16 / h["row6"] + link * i / 8) / 256e3 for i in range(1, 9))'
assert src.count(a) == 1
ns = {"__file__": str(W0 / "play.py"), "__name__": "play2"}
exec(compile(src.replace(a, "").replace('__name__ == "__main__"', "False"), "play2", "exec"), ns)
old = json.loads((W0 / "old/final_1125.json").read_text())["base"]
n = 0
for m in load_models()[::3]:
    for c in (8000, 114400):
        k = f"{m['file']}@{c}"
        if c > m["model"]["context"]: continue
        r = ns["best_run"](m, c, {**ns["H"], "wport": 1e9, "row6": 8, "shares": (old[k].get("k", 1.0),)}, only=[old[k]["requests"]])
        assert abs(r["tok_s"] / old[k]["tok_s"] - 1) < 1e-3, (k, r["tok_s"], old[k]["tok_s"]); n += 1
print(n, "points equal to the run before")
