import json, sys
from pathlib import Path
r = json.loads((Path(__file__).parent / "robust.json").read_text())
print("MODELS")
for x in r["models"] + r["future"]:
    print(x["file"].ljust(20), f"T {x['layer_us']:6.0f} us {x['hbf_gb']:5d} GB fits {x['fits_flash']} q {x['q']}", end="")
    for c, y in x["contexts"].items():
        print(f" | {int(c)//1000:3d}K n {y['requests']:3d} {y['util']:.2f} {y['limit'][:8]:8s} n90 {y['requests_90']:4d}", end="")
    print()
print("PARTS (products per token and MoE layer, M; HBM share of W)")
for k, v in r["parts"].items():
    print(k.ljust(20), {a: round(b / 1e6) for a, b in v["products"].items()}, "more", round(v["bf16_more"] / 1e6), v["hbm"])
print("CHANGES at 114K: use at 128 requests / requests with 90 %")
names = list(r["changes"])
print(names)
for k in r["changes"]["planned"]:
    print(k.ljust(20), " ".join(f"{r['changes'][n][k]['requests']:3d} {r['changes'][n][k]['util']:.2f}/{r['changes'][n][k]['requests_90']:<4d}" for n in names))
for n in names:
    c = [v["util"] >= 0.9 and v["requests"] >= 100 for k, v in r["changes"][n].items() if k not in ("linear-loop", "two-bit", "wide-latent")]
    print(n, "models with 90 % at 100 or more requests, 114K:", sum(c), "tokens/s of all models:", sum(v["tok_s"] for k, v in r["changes"][n].items() if k not in ("linear-loop", "two-bit", "wide-latent")))
