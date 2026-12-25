"""What it costs to pass intermediate results through HBM: bytes written and read again are added to the HBM traffic of the gap.
Per token and layer: I operands of matrix products (E4M3; both dies need them), O results (BF16; half of them for tokens of the other die), qs queries, vs attention results (BF16)."""
from table import *
from plane2 import flows
import sys
base = limited(16)
def passing(fi, fo, fq, fv):
    memo = {}
    def c(op, m, ctx, q, state_macs=4, grain=None, streams=None):
        x = base(op, m, ctx, q, state_macs=state_macs, grain=grain, streams=streams)
        k = (m["file"], repr(op))
        if k not in memo:
            memo[k] = flows(m, op)[:4]
        I, O, qs, vs = memo[k]
        x["blocks"] = x["blocks"] + q * (fi * I + fo * O + fq * qs + fv * vs)
        return x
    return c
if __name__ == "__main__":
    opt = {"nothing": (0, 0, 0, 0), "queries": (0, 0, 2, 0), "queries, operands on both dies": (4, 0, 2, 0), "queries, operands of the other die only": (2, 0, 2, 0), "queries, operands on both dies, results for the other die": (4, 1, 2, 0),
           "all": (4, 2, 2, 2), "all, operands only for the other die": (2, 2, 2, 2)}
    ref = {}
    for name, f in opt.items():
        mf.cost = passing(*f)
        line, far = f"{name:60s}", ""
        for ctx in (8000, 32000, 114400, 294000):
            ms = [m for m in models if ctx <= m["model"]["context"]]
            r = [run(m, ctx, D) for m in ms]
            if name == "nothing":
                ref[ctx] = r
            q = [a["tok_s"] / b["tok_s"] for a, b in zip(r, ref[ctx])]
            line += f" {100 * math.exp(sum(map(math.log, q)) / len(q)) - 100:+6.1f} ({sum(x['util'] >= .8995 for x in r):2d})"
            if ctx in (8000, 114400):
                far += f" | {ctx}: " + ", ".join(f"{m['file']} {b['util']:.2f}->{a['util']:.2f}" for _, m, a, b in sorted(zip(q, ms, r, ref[ctx]), key=lambda t: t[0])[:7])
        print(line + far, flush=True)
