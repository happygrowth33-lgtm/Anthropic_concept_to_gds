"""MiniMax M3 and M3.1-Flash make a list of their own for every key/value head: more scores leave the rows (groups of 8 rows give only their largest). Does it cost time?"""
import play
from play import *
src = (W0 / "play.py").read_text()
a = 'Tq * kb / 2 / max(1, x["unit"] // x["every"]))'
assert src.count(a) == 1
B = json.loads((W0 / "final.json").read_text())["base"]
ns = {}
code = src.replace(a, 'Tq * x["heads"] * kb / 2 / min(8, max(1, x["unit"] // x["every"])))').replace('__name__ == "__main__"', "False")
ns["__file__"] = str(W0 / "play.py"); ns["__name__"] = "play2"
exec(compile(code, "play2", "exec"), ns)
for m in load_models(future=False):
    if m["file"] not in ("minimax-m3", "minimax-m3.1-flash"): continue
    for c in (8000, 114400, 294000):
        b = B[f"{m['file']}@{c}"]
        r = ns["best_run"](m, c, {**ns["H"], "shares": (b["k"],)}, only=[b["requests"]])
        print(m["file"], c, "tokens/s before", b["tok_s"], "now", r["tok_s"], "use", b["use"], r["use"])
