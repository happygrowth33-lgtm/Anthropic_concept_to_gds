"""All models at 8K, 32K, 114K, 294K with one setting changed at a time; results in runs.json, one line per setting.   python runs.py [name ...]
One share k of the HBM for a whole step (the setting k_share is constant while traffic runs): the best of 0, 1/2 and 1 for every model and length."""
import time
from play import *
F = W0 / "runs.json"
CTX = (8000, 32000, 114400, 294000)
ALL = load_models()
SET = {
 "base": {},
 "96 tiles": dict(tiles=48),
 "16 MiB of scratch RAM": dict(mib=16),
 "16 clusters": dict(lanes=256), "12 clusters": dict(lanes=192), "32 clusters": dict(lanes=512),
 "one list per tile": dict(lists=1), "two lists per tile": dict(lists=2),
 "whole lists only": dict(parts=1),
 "operands 128 bytes per cycle": dict(x=128), "operands 256 bytes per cycle": dict(x=256),
 "all matrices from one copy": dict(own=0), "weights once per die below 52 beats": dict(own=52), "all weights once per die": dict(own=10**6),
 "no more slices than needed": dict(slices=1),
 "one wave": dict(waves=1), "up to 2 waves": dict(waves=2), "up to 4 waves": dict(waves=4),
 "link 118 GB/s": dict(link=118e3), "link 472 GB/s": dict(link=472e3),
 "down results word by word": dict(down="words"),
 "latency 0.4 us": dict(lat=.4), "latency 1.6 us": dict(lat=1.6),
 "ring first": dict(shares=(0.0,)), "loads first": dict(shares=(1.0,)), "half for the loads": dict(shares=(.5,)), "share per layer": dict(shares=(0.0, .5, 1.0)),
 "4 KiB pieces": dict(grain="block"),
 "tiles that take no time": dict(free=("tiles",)), "vector tiles that take no time": dict(free=("vector",)), "HBM that takes no time": dict(free=("hbm",)), "link that takes no time": dict(free=("link",)), "no latency": dict(free=("latency",)),
 "everything overlaps": dict(over=True),
}
ONE = {"ring first", "loads first", "half for the loads", "share per layer", "everything overlaps"}
def one(m, ctx, h, name):
    top = max(1, min(128, memory(m, ctx, h)))
    ks = [h["shares"]] if name in ONE else [(BASE[f"{m['file']}@{ctx}"].get("k", 1.0),)] if BASE else [(0.0,), (.5,), (1.0,)]
    return max((best_run(m, ctx, {**h, "shares": k}, only=[top]) for k in ks), key=lambda r: r["tok_s"])
BASE = {}
def run(name):
    h = {**H, **SET[name]}
    return {f"{m['file']}@{c}": one(m, c, h, name) for m in ALL for c in (CTX if name in FOUR or not BASE else (8000, 114400)) if c <= m["model"]["context"]}
FOUR = {"base"}
def mean(a, b, c):
    ks = [k for k in b if k.endswith(f"@{c}") and k in a]
    return math.exp(sum(math.log(a[k]["tok_s"] / b[k]["tok_s"]) for k in ks) / len(ks)) * 100 - 100 if ks else 0.0
if __name__ == "__main__":
    D = json.loads(F.read_text()) if F.exists() else {}
    for n in sys.argv[1:] or SET:
        if n in D and not sys.argv[1:]: continue
        BASE.update(D.get("base", {}) if n != "base" else {})
        t0 = time.process_time(); D[n] = run(n); F.write_text(json.dumps(D))
        b = D["base"]
        u = D[n]
        cnt = " | ".join(f"{sum(u[k].get('use', 0) >= .9 and 'layer' in u[k] for k in u if k.endswith(f'@{c}'))},{sum(u[k].get('use', 0) >= .5 and 'layer' in u[k] for k in u if k.endswith(f'@{c}'))} of {sum('layer' in u[k] for k in u if k.endswith(f'@{c}'))}" for c in CTX if f"minimax-m4@{c}" in u)
        m4 = " ".join(f"{u[f'minimax-m4@{c}']['use']:.3f}" for c in CTX if f"minimax-m4@{c}" in u)
        fl = " ".join(f"{u[f'deepseek-v4.1-flash@{c}']['use']:.3f}" for c in CTX if f"minimax-m4@{c}" in u)
        print(f"{n:36s} " + " ".join(f"{mean(u, b, c):+6.1f}" for c in CTX) + f" | M4 {m4} | V4.1-Flash {fl} | {cnt} | {time.process_time() - t0:.0f} s", flush=True)
