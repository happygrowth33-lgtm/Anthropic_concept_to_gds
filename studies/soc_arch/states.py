"""States of linear attention: on the attention tiles at different speeds, or on the vector tiles."""
from loads3 import *
D = {**C, "mat": factor(64, 64)}                                         # the design of the brief: 96 tiles, 48 per half cut to fit, operands 64 bytes per cycle
def slower(f):
    import modelfile
    def g():
        pass
    return f
if __name__ == "__main__":
    lin = [m for m in models if any(L.get("attention", {}).get("kind") in ("delta", "mamba2") for L in m["layer"].values())]
    old = mf.cost
    def with_state(mult, bf=1.0):
        def c(op, m, ctx, q, state_macs=4, grain=None, streams=None):
            return old(op, m, ctx, q, state_macs=4 * mult, grain=grain, streams=streams)
        return c
    print("tokens/s against states at full speed on the attention tiles; 114K context")
    ref = {m["file"]: run(m, min(114400, m["model"]["context"]), D) for m in lin}
    for name, mult, vec in (("tiles, 2 x slower", 2, False), ("tiles, 4 x slower", 4, False), ("tiles, 8 x slower", 8, False), ("tiles, 16 x slower", 16, False), ("vector tiles, FP32", 1, True), ("vector tiles, BF16", .5, True)):
        mf.cost = with_state(mult)
        print(f"{name:24s}", ", ".join(f"{m['file']} {ref[m['file']]['util']:.2f}->{run(m, min(114400, m['model']['context']), {**D, 'state_vec': vec})['util']:.2f}" for m in lin))
    mf.cost = old
    for m in lin:
        ops = mf.expand(m)
        for k, o in ops.items():
            for t in o["state"]:
                n = ref[m["file"]]["requests"]
                b = n * t["heads"] * t["key"] * t["value"] * t["bytes"]
                print(f"{m['file']:20s} {k:8s} {t}  {b / 1e6:7.1f} MB per layer, {b / t['bytes'] / 192 / 8 / 1e3:6.1f} us to write from 192 tiles at 8 numbers per cycle, layer {ref[m['file']]['layer_us']} us")
    print("time of a state job set by the rate at which a tile writes the new state, numbers per cycle; most layers of the gap")
    def limited(w, every=1):
        def c(op, m, ctx, q, state_macs=4, grain=None, streams=None):
            x = old(op, m, ctx, q, state_macs=max(4, 8192 / (w * q * every)), grain=grain, streams=streams)
            x["state_bytes"] = x["state_bytes"] / every
            return x
        return c
    for w, every in ((4, 1), (8, 1), (16, 1), (32, 1), (8, 2), (8, 4)):
        mf.cost = limited(w, every)
        for ctx in (8000, 114400):
            print(f"{w:3d} per cycle, written every {every} steps, {ctx:6d} tokens", ", ".join(f"{m['file']} {run(m, min(ctx, m['model']['context']), D)['util']:.2f}" for m in lin))
    mf.cost = old
    print("no limit,  8000", ", ".join(f"{m['file']} {run(m, 8000, D)['util']:.2f}" for m in lin))
