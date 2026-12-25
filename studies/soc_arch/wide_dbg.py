import re, sys
src = open("design.py").read()
exec(compile(src.split('if __name__ == "__main__":')[0], "design.py", "exec"))
m = [mf.load(f) for f in sorted((M / "models").glob("*.toml")) if "dots" in f.name][0]
def runs(ctx):
    c = design(); mf.cost = c; mf.STEPS["mix"] = MIX * .5; c.n = 1
    top = max(1, min(128, perf.plan(m, 1, ctx, D)["max_requests"]))
    out = []
    for n in sorted({top} | {n for n in range(max(1, int(top * .8)), top + 1) if n % (8 if top > 64 else 4) == 0}):
        c.n = n
        r = perf.plan(m, n, ctx, D)
        out.append((n, round(r["util"], 3), r["tok_s"]))
    mf.STEPS["mix"] = MIX
    return out
for ctx in (114400, 8000, 114400, 294000, 114400):
    print(ctx, runs(ctx), flush=True)
