"""Short form of rows.json with the first limit, for the structured result.   python rows2.py"""
import json
T = {r["model"]: r for r in json.load(open("table3.json"))}
R = json.load(open("rows.json"))
for x in R:
    r = T[x["model"]]; ks = [c for c in ("8000", "114400", "294000") if c in r]; name = {"8000": "8K", "114400": "114K", "294000": "294K"}
    lim = r["114400"].get("limit", "-").strip()
    if x["model"].startswith("Future B"): a = "runs as a build with 4-bit weights: flash 0.99, 0.99, 1.00; 2,264, 1,389, 538 tokens/s at 8K, 114K, 294K"
    elif "use" in r[ks[0]]: a = "runs: flash " + ", ".join(f"{r[c]['use']:.2f}" for c in ks) + "; " + ", ".join(f"{r[c]['tok_s']:,}" for c in ks) + " tokens/s at " + ", ".join(name[c] for c in ks) + ("" if lim == "-" else f"; first limit {lim}")
    else: a = "runs, dense, flash unused: " + ", ".join(f"{r[c]['tok_s']:,}" for c in ks) + " tokens/s at " + ", ".join(name[c] for c in ks)
    x["after"] = a
print(json.dumps(R, separators=(",", ":")).replace("},{", "},\n{"))
