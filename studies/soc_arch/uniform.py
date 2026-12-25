"""The data flow of the brief: attention tiles, vector tiles and engines meet only in HBM. Counted per token and layer, bytes written + read again:
  operands of the matrix products   E4M3, written into the HBM of both dies, read once in each                    4 I
  results of the matrix products    BF16, written into the die of the token, read once                            2 O
  queries                           E4M3                                                                          2 Q
  results of attention              E4M3, they are operands of the next product (inside I); behind a gate BF16    2 V
  residual streams                  BF16, read and written for every sublayer                                     4 D per stream (earlier blocks: read only)
  sums of the experts               BF16, one from every stack that holds a chosen expert                         4 D_e x stacks
  new keys, values, index keys      the last word is read, changed and written                                    2 x bytes per token of context
Operands of the other die's tokens and half of the results cross between the dies: at most 236 GB/s in each direction."""
from copies import *
from loads3 import factor
LINK = 236e3                                                            # one module: packets of 2,128 bits in flits of 2,000 bits, 0.98 flits per cycle (calculated)
D = {**C, "mat": factor(64, 256), "lanes72": 8}
def gated(m):
    return any(L.get("attention", {}).get("gate") for L in m["layer"].values())
def extra(m, o):
    Dm, r = m["model"]["hidden"], m.get("residual", {})
    sub = bool(o["attend"] or o["state"]) + bool(o["experts"] or any(t["n"] == "ffn" for t in o["matrix"]))
    s = r.get("streams", 1)
    res = sub * (4 * Dm * s if r.get("kind") != "blocks" else 2 * Dm * (1 + r["blocks"]))
    e = m.get("moe")
    sums = 4 * e["input"] * 4 * (1 - .75 ** e["choices"]) if e and o["experts"] else 0
    return res, sums, 2 * o["grow"]
def uniform(far=True, parts="IOQVRSK"):
    memo = {}
    def c(op, m, ctx, q, state_macs=4, grain=None, streams=None):
        x = base(op, m, ctx, q, state_macs=state_macs, grain=grain, streams=streams)
        k = (m["file"], repr(op))
        if k not in memo:
            memo[k] = flows(m, op)[:4] + extra(m, op)
        I, O, qs, vs, res, sums, kv = memo[k]
        x["blocks"] = x["blocks"] + q * (4 * I * ("I" in parts) + 2 * O * ("O" in parts) + 2 * qs * ("Q" in parts) + 2 * vs * gated(m) * ("V" in parts) + res * ("R" in parts) + sums * ("S" in parts) + kv * ("K" in parts))
        if far:
            x["lanes"] = max(x["lanes"], (I + O / 2) / 2 / LINK * 384 * 2e3)
        return x
    return c
if __name__ == "__main__":
    def all_of(cost, hw=D):
        mf.cost = cost
        return {c: {m["file"]: run(m, c, hw) for m in models if c <= m["model"]["context"]} for c in ctxs}
    ref = all_of(passing(0, 0, 0, 0))
    print("tokens/s against the same chip without any of this traffic, geometric mean at 8K, 32K, 114K, 294K; use of the flash at 8K / 114K of", ", ".join(show))
    for k, v in {"operands, results": uniform(False, "IO"), "+ queries, gated results": uniform(False, "IOQV"), "+ residual streams": uniform(False, "IOQVR"), "+ sums of the experts": uniform(False, "IOQVRS"), "+ new keys and values": uniform(False),
                 "+ 236 GB/s between the dies": uniform()}.items():
        r = all_of(v)
        far = sorted((r[8000][x]["tok_s"] / ref[8000][x]["tok_s"], x) for x in ref[8000])[:4]
        print(f"{k:32s}", " ".join(f"{g(r[c], ref[c]):+6.1f}" for c in ctxs), "|", "  ".join(f"{r[8000][x]['util']:.2f}/{r[114400][x]['util']:.2f}" for x in show), "|", ", ".join(f"{x} {100 * a - 100:+.0f} %" for a, x in far))
