"""Final data flow of the brief: attention tiles and vector tiles meet only in HBM. A tile pulls operands, weights, keys and values and pushes its results; attention results are
rounded in the tile and are the operands of the next product, except where a gate works on them. One copy of the fixed weights in the package (what crosses is limited by the
link between the dies) or one per die, whichever is faster for a model."""
from copies import *
LINK = 237e3                                                            # bytes per us and direction between the dies: words of 2,113 bits in flits of 2,000 bits, 0.98 flits per cycle (calculated)
def gated(m):
    return any(L.get("attention", {}).get("gate") for L in m["layer"].values())
def final(one, direct=False, far=True, vs_in_vec=None):
    memo = {}
    def c(op, m, ctx, q, state_macs=4, grain=None, streams=None):
        x = base(op, m, ctx, q, state_macs=state_macs, grain=grain, streams=streams)
        k = (m["file"], repr(op))
        if k not in memo:
            memo[k] = flows(m, op)[:4]
        I, O, qs, vs = memo[k]
        v = 2 if (gated(m) if vs_in_vec is None else vs_in_vec) else 0
        b = (4 * I + 2 * O if one else 2 * I + 2 * O) + 2 * qs + v * vs
        if direct:                                                      # results of its own tokens go straight into the vector tile
            b -= (O if one else 2 * O) + v * vs
        x["blocks"] = x["blocks"] + q * b
        if one and far:
            x["lanes"] = max(x["lanes"], (I + O / 2) / 2 / LINK * 384 * 2e3)
        return x
    return c
if __name__ == "__main__":
    def all_of(cost, hw):
        mf.cost = cost
        return {c: {m["file"]: run(m, c, hw) for m in models if c <= m["model"]["context"]} for c in ctxs}
    ref = all_of(passing(0, 0, 0, 0), D)
    res = {"one copy per package, no limit between the dies": all_of(final(True, far=False), D), "one copy per package": all_of(final(True), D), "one copy per die": all_of(final(False), D2),
           "one copy per package, own results straight into the vector tile": all_of(final(True, True), D), "one copy per die, results straight into the vector tile": all_of(final(False, True), D2)}
    print("tokens/s against one copy without any detour, geometric mean at 8K, 32K, 114K, 294K; use of the flash at 8K / 114K of", ", ".join(show))
    for k, r in res.items():
        print(f"{k:64s}", " ".join(f"{g(r[c], ref[c]):+6.1f}" for c in ctxs), "|", "  ".join(f"{r[8000][x]['util']:.2f}/{r[114400][x]['util']:.2f}" for x in show))
    for a, b, n in (("one copy per package", "one copy per die", "better of the two"), ("one copy per package, own results straight into the vector tile", "one copy per die, results straight into the vector tile", "better of the two, straight")):
        best = {c: {k: max(res[a][c][k], res[b][c][k], key=lambda r: r["tok_s"]) for k in res[a][c]} for c in ctxs}
        print(f"{n:64s}", " ".join(f"{g(best[c], ref[c]):+6.1f}" for c in ctxs), "|", "  ".join(f"{best[8000][x]['util']:.2f}/{best[114400][x]['util']:.2f}" for x in show), "| one per die wins for", [sum(res[b][c][k]["tok_s"] > 1.003 * res[a][c][k]["tok_s"] for k in best[c]) for c in ctxs])
