"""Future B (2-bit experts) as a 4-bit build, because the circuits of the brief have no 2-bit weights; chain model of play.py, best k of 0, 1/2, 1. Writes fb5.json."""
from play import *
m = mf.load(W0 / "models" / "future" / "two-bit.toml")
out = {}
for name in ("2 bits", "4 bits"):
    if name == "4 bits": m["moe"]["weight_run"] = "fp4_32"
    for L in m["layer"].values():
        assert not ("moe" in L and "weight" in L["moe"])
    out[name] = {}
    for c in (8000, 32000, 114400, 294000):
        top = max(1, min(128, memory(m, c)))
        r = max((best_run(m, c, {**H, "shares": (k,)}, only=[top]) for k in (0.0, .5, 1.0)), key=lambda r: r["tok_s"])
        out[name][c] = r
        print(name, c, r["requests"], r["tok_s"], r["use"], r["k"], r["waves"], r["records"], r["all_records"], flush=True)
(W0 / "fb5.json").write_text(json.dumps(out))
print("real 2 bits against 4:", [round(out["2 bits"][c]["tok_s"] / out["4 bits"][c]["tok_s"] - 1, 3) for c in out["4 bits"]])
