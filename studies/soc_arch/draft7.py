"""M4: what if the five draft layers had to run once per drafted token (seven passes) instead of once per step (DSpark drafts a block of tokens per pass)?"""
import copy, sys
sys.dont_write_bytecode = True
from play import *
m = next(x for x in load_models() if x["file"] == "minimax-m4")
w = 5 * 541.3e6
b = copy.deepcopy(m); b["draft"]["weights"] = 7 * w; b["draft"]["layers"] = 35          # layers: only the latency and the default weights use it
for ctx in (8000, 114400, 294000):
    r = [max((best_run(x, ctx, {**H, "shares": (k,)}, only=(128,)) for k in H["shares"]), key=lambda r: r["tok_s"]) for x in (m, b)]
    print(ctx, [(x["use"], x["tok_s"]) for x in r])
