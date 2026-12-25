"""Prints the chain of one layer: python show.py model ctx layer waves"""
from play import *
m = next(x for x in load_models() if x["file"] == sys.argv[1]); ctx = int(sys.argv[2])
n = int(sys.argv[5]) if len(sys.argv) > 5 else best_run(m, ctx)["requests"]
p = Play(m, ctx, n)
W = int(sys.argv[4]); q = p.q
out, leave, act, nrec, wread, bs = p.chain(sys.argv[3], W, q, True)
Rw, a, nw, tok = p.wave(W, q)
print(sys.argv[1:], "requests", n, "per half and wave", Rw, "sets", a, "waves", nw, "tokens of a wave", tok, "records tiles, vector", nrec, "activations", round(act, 1), "after step", leave, "beside", [round(x, 1) for x in bs])
for i, x in enumerate(out):
    print(f"{i:2d} {'VT'[not x[0]]} load {x[1]:6.1f} compute {x[2]:6.1f} last {x[3]:6.1f} | operands {x[4] / 1e6:7.1f} MB = {x[4] / RD:5.1f} us, stream {x[5] / 1e6:7.1f} MB = {x[5] / RD:5.1f} us, link {x[6] / 236e3:5.1f} us")
