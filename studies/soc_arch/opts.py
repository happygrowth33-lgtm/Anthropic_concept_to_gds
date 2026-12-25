"""Settings of play.py side by side: use of the flash at 8K and 114K for a few models."""
from play import *
sel = "minimax-m4,deepseek-v4.1-flash,deepseek-v4-pro,deepseek-v3.2,glm-5.4,kimi-k2.7,step-5-preview,minimax-m3,mistral-large-4,kimi-k3.1-pro,qwen3.8-2.4t".split(",")
ms = [m for m in load_models() if m["file"] in sel]
base = {}
def line(name, **k):
    h = {**H, **k}
    out = []
    for m in ms:
        for ctx in (8000, 114400):
            if ctx > m["model"]["context"]: continue
            r = best_run(m, ctx, h, only=[max(1, min(128, memory(m, ctx, h)))])
            out.append((m["file"], ctx, r))
    if not base: base.update({(a, c): r for a, c, r in out})
    g = {c: math.exp(sum(math.log(r["tok_s"] / base[a, c]["tok_s"]) for a, cc, r in out if cc == c) / sum(cc == c for _, cc, _ in out)) * 100 - 100 for c in (8000, 114400)}
    u = {}
    for a, c, r in out: u.setdefault(a, []).append(f"{r['use']:.2f}")
    print(f"{name:44s} {g[8000]:+5.1f} {g[114400]:+5.1f} | " + " ".join(f"{'/'.join(v)}" for a, v in u.items()), flush=True)
if __name__ == "__main__":
    print(" " * 58 + " ".join(m["file"][:9].rjust(9) for m in ms))
    line("96 tiles per die, 24 clusters, 16 MiB")
    line("96 tiles, no scratch RAM", mib=0)
    B = dict(tiles=32, mib=0)
    line("64 tiles", **B)
    base.clear()
    line("64 tiles", **B)
    line("64 tiles, 16 MiB of scratch RAM", **{**B, "mib": 16})
    line("64 tiles, 16 clusters", **B, lanes=256)
    line("64 tiles, 12 clusters", **B, lanes=192)
    line("64 tiles, 8 clusters", **B, lanes=128)
    line("64 tiles, 32 clusters", **B, lanes=512)
    line("64 tiles, operands 256 bytes per cycle", **B, x=256)
    line("64 tiles, operands 128 bytes per cycle", **B, x=128)
    line("64 tiles, own below 16 beats", **B, own=16)
    line("64 tiles, own below 52 beats", **B, own=52)
    line("64 tiles, one list per tile", **B, lists=1)
    line("64 tiles, two lists per tile", **B, lists=2)
    line("64 tiles, link 118 GB/s", **B, link=118e3)
    line("64 tiles, all overlaps", **B, over=True)
