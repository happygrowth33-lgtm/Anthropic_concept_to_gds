"""All index scans on the FP8 tiles, keys in the rows; M4 included."""
from decide import *
A = {**F, "scans": "fp8"}
v = {"study: 33 units, FP8 tiles at full rate for the others": (F,),
     "M4 on 33 units, others on FP8 tiles, keys in rows": ({**A, "keyrows": True},),
     "all on FP8 tiles, keys in rows, M4 too": ({**A, "keyrows": True, "m4_index": False},),
     "all on FP8 tiles, half rate, M4 too": ({**A, "scan8": 2.0, "m4_index": False},)}
table(v, (F,), show=6)
m4 = next(m for m in models if m["file"] == "minimax-m4")
for name, hw in (("33 units", F), ("FP4 expert tiles", {**F, "index": 0.93}), ("FP8 tiles, keys in rows", {**A, "keyrows": True, "m4_index": False})):
    for ctx in (114400, 294000):
        r = perf.plan(m4, 128, ctx, hw)
        print(f"M4 {name:26s} {ctx:6d}: use {r['util']}, gap {r['att_share']}, step {r['step_ms']} ms, tokens/s {r['tok_s']}, most requests with 0.9 (speed, with memory) {perf.most(m4, ctx, hw)}")
