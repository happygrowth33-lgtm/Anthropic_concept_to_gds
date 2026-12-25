"""Keys and values of MiniMax M4 that stay in flash: sizes, requests with and without the pool of hot blocks, cost in time, load of flash and vector tiles.
Facts from the paper on the served model (arXiv 2612.09588): entry of 256 bytes per token and layer, unit of 16 tokens = 4 KiB, 128 units chosen per token, 66 of 68 layers in flash, 16K tokens per request and layer in HBM,
294 to 311 different units per request, layer and step, 2.32 % of them missing at 128 requests (205.9 MB per step), choice made from the state two layers earlier.   python pool.py"""
import copy, sys
sys.dont_write_bytecode = True
from play import mf, H, Play, memory, load_models
import play
def best_run(m, ctx):                                                   # one share k of the HBM for the whole step, as in runs_final.py
    return max((play.best_run(m, ctx, {**H, "shares": (k,)}) for k in H["shares"]), key=lambda r: r["tok_s"])
m = next(x for x in load_models() if x["file"] == "minimax-m4")
LAY, KV, IDX, UNIT, HOT = 66, 256, 18, 16, 16384
print("HBM per request, MB: index + two layers complete + pool + map and owners")
for ctx in (8000, 32000, 114400, 294000, 1048576):
    idx, two, pool, mp = 68 * IDX * ctx, 2 * KV * ctx, LAY * HOT * KV, LAY * ctx / UNIT * 8 + LAY * HOT / UNIT * 8
    full = 68 * (KV + IDX) * ctx
    print(f"  {ctx:8d}: {idx / 1e6:7.1f} + {two / 1e6:6.1f} + {min(pool, LAY * KV * ctx) / 1e6:6.1f} + {mp / 1e6:5.1f} = {(idx + two + min(pool, LAY * KV * ctx) + mp) / 1e6:7.1f}   model file {(m['kv']['per_token'] * ctx + m['kv']['fixed']) / 1e6:7.1f}   everything in HBM {full / 1e6:8.1f}   in flash {LAY * KV * ctx / 1e6:8.1f}")
allhbm = copy.deepcopy(m); allhbm["kv"] = dict(per_token=68 * (KV + IDX), fixed=0.0)
print("\nM4, requests that fit and tokens/s, with the pool against everything in HBM")
for ctx in (8000, 32000, 114400, 294000):
    a, b = best_run(m, ctx), best_run(allhbm, ctx)
    print(f"  {ctx:7d}: pool {memory(m, ctx)} fit, {a['requests']} used, {a['tok_s']} tokens/s, use {a['use']:.3f}   all in HBM {memory(allhbm, ctx)} fit, {b['requests']} used, {b['tok_s']} tokens/s, use {b['use']:.3f}")
class Pool(Play):
    """plan: us of the program that finds the blocks, copy: us until the last missing block is in HBM. ahead: scan, program and copies belong to the choice for two layers later, so they run beside the experts."""
    plan, copy, ahead = 0.0, 0.0, False
    def chain(s, k, W, q, first):
        key = k, W, q, first
        if key in s.memo: return s.memo[key]
        out, leave, act, nrec, wread, bs, fl = Play.chain(s, k, W, q, first)
        i = next(j for j, x in enumerate(out) if x[0] == 0 and x[4] == 0 and x[7] == 0 and x[5] > 0)      # the scan of the index
        nw = s.wave(W, q)[2]
        out = list(out)
        if s.ahead and s.ops[k]["experts"]:
            scan = out.pop(i); leave -= 1
            bs = bs[0] + (scan[1] + scan[2]) * nw, bs[1] + scan[5] * nw
        else:
            out.insert(i + 1, [1, 0.0, s.plan / nw + .001, s.plan / nw + .001, 0.0, 0.0, 0.0, 0.0]); out.insert(i + 2, [1, 0.0, s.copy + .001, s.copy + .001, 0.0, 0.0, 0.0, 0.0]); leave += 2
        s.memo[key] = out, leave, act, nrec, wread, bs, fl
        return s.memo[key]
def run(ctx, plan, cp, ahead):
    Pool.plan, Pool.copy, Pool.ahead = plan, cp, ahead
    return max((Pool(m, ctx, 128, {**H, "shares": (k,)}).step() for k in H["shares"]), key=lambda r: r["tok_s"])
if __name__ == "__main__":
    print("\nuse of the flash and tokens/s of M4 with 128 requests")
    for name, p, c, a in (("as in final.json", 0, 0, False), ("program 60 us, copies 20 us, all in the chain", 60, 20, False), ("program 60 us, copies 40 us, all in the chain", 60, 40, False), ("program 120 us, copies 100 us, all in the chain", 120, 100, False), ("choice two layers ahead (as the model does)", 0, 0, True)):
        print(f"  {name:50s}", " | ".join("{use:.4f} {tok_s}".format(**run(x, p, c, a)) for x in (8000, 114400, 294000)))
    step = 128 * 4.16 / 4018
    miss = 205.9e6 / 4096
    print(f"\nmissing blocks: {miss:.0f} per step, {miss / LAY:.0f} per layer, {miss / LAY / 64:.1f} per channel and layer, {miss / LAY / 128:.1f} per request and layer; {205.9e6 / step / 1e9 / 4:.2f} GB/s per stack")
    new = 128 * 4.16 * LAY / UNIT
    print(f"new units: {new:.0f} pages of 4 KiB per step = {new * 4096 / step / 1e6 / 4:.1f} MB/s per stack")
    print(f"program: {8 * 129} list entries and about 300 different units per request; 10 and 30 cycles each = {(8 * 129 * 10 + 300 * 30) / 1e3:.0f} us per request at 1 GHz, 3 requests on the busiest of 48 clusters = {3 * (8 * 129 * 10 + 300 * 30) / 1e3:.0f} us of {1940} us per layer")
    print(f"map read: {294000 / 16 * 8 * 128 / 1e6:.1f} MB per layer at 294K = {294000 / 16 * 8 * 128 / (2 * 4 * 256e3):.1f} us through row 6")
