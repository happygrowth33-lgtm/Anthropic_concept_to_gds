"""How much RAM beside the HBM ports is worth it? Regions of intermediate results (operands, results, queries, gated results of attention) that fit stay out of HBM.
A region of z bytes per die for all tokens is kept if z x w fits into half the RAM (one region is filled while the one before is read); w: the tokens may pass in up to `waves` waves of at least 128 tokens.
Residual streams, sums of the experts, keys and values always lie in HBM."""
from uniform import *
from loads import products
def regions(m, o):
    """(bytes per token of the package that a die holds, bytes of HBM traffic per token) of every region of a layer"""
    out = []
    for i, per, outs, grp in products(m, o):
        out += [(i, 4 * i), (outs, 2 * 2 * outs)]                       # operands: E4M3 of all tokens on each die; results: BF16 of half the tokens
    for t in o["attend"]:
        out.append((t["heads"] * t["key"] / 2, 2 * t["heads"] * t["key"]))
        if gated(m):
            out.append((t["heads"] * t["value"], 4 * t["heads"] * t["value"]))
    for t in o["state"]:
        out.append((t["heads"] * (2 * t["key"] + t["value"]) / 2, 2 * t["heads"] * (2 * t["key"] + t["value"])))
        if gated(m):
            out.append((t["heads"] * t["value"], 4 * t["heads"] * t["value"]))
    for t in o["scan"]:
        out.append((t["heads"] * t["dim"] / 2, 2 * t["heads"] * t["dim"]))
    return out
def with_ram(mib, waves=4, far=True, n=128):
    memo = {}
    def c(op, m, ctx, q, state_macs=4, grain=None, streams=None):
        x = base(op, m, ctx, q, state_macs=state_macs, grain=grain, streams=streams)
        k = (m["file"], repr(op))
        if k not in memo:
            memo[k] = regions(m, op), flows(m, op)[:4], extra(m, op)
        reg, (I, O, qs, vs), (res, sums, kv) = memo[k]
        tok = c.n * q
        w = max(1, min(waves, tok // 128))
        left = sum(b for z, b in reg if z * tok / w > mib * 2**20 / 2)
        x["blocks"] = x["blocks"] + q * (left + res + sums + kv)
        if far:
            x["lanes"] = max(x["lanes"], (I + O / 2) / 2 / LINK * 384 * 2e3)
        return x
    c.n = n
    return c
def run_ram(m, ctx, mib, waves=4, far=True, hw=D):
    c = with_ram(mib, waves, far)
    mf.cost = c
    c.n = max(1, min(128, perf.plan(m, 1, ctx, hw)["max_requests"]))
    return run(m, ctx, hw)
if __name__ == "__main__":
    mf.cost = passing(0, 0, 0, 0)
    ref = {c: {m["file"]: run(m, c, D) for m in models if c <= m["model"]["context"]} for c in ctxs}
    print("tokens/s against the same chip without any of this traffic, geometric mean at 8K, 32K, 114K, 294K; use of the flash at 8K / 114K of", ", ".join(show))
    for mib, waves, far in ((0, 1, False), (8, 4, False), (16, 4, False), (32, 1, False), (32, 2, False), (32, 4, False), (64, 4, False), (1e6, 1, False), (0, 1, True), (16, 4, True), (32, 1, True), (32, 4, True), (64, 4, True)):
        r = {c: {m["file"]: run_ram(m, c, mib, waves, far) for m in models if c <= m["model"]["context"]} for c in ctxs}
        far8 = sorted((r[8000][x]["tok_s"] / ref[8000][x]["tok_s"], x) for x in ref[8000])[:4]
        print(f"{mib if mib < 1e5 else 'any':>5} MiB per die, {waves} waves{', 236 GB/s between the dies' if far else '':28s}", " ".join(f"{g(r[c], ref[c]):+6.1f}" for c in ctxs), "|", "  ".join(f"{r[8000][x]['util']:.2f}/{r[114400][x]['util']:.2f}" for x in show), "|", ", ".join(f"{x} {100 * a - 100:+.0f} %" for a, x in far8), flush=True)
