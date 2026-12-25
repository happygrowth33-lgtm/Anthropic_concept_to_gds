"""Where should the index scans of other models run? FP4 expert tiles in the gap (64 scores of 128 products per cycle and channel), FP8 tiles at full, half or a quarter of their products."""
from decide import *
U = 8 / 9 * 64 * 8192 * 2 / 1e6
v = {"index only on FP4 tiles, 8-bit keys and queries as digits": (idx(U, U / 2),),
     "same, 8-bit keys as digits, queries as one FP4 digit": (idx(U, U),)}
for s in (1, 2, 4):
    v[f"FP4 tiles or FP8 tiles, whichever is faster; FP8 tiles at 1/{s} of their products"] = (bst(U, U / 2, scan8=float(s)),)
v["FP8 tiles alone (M4 on FP4 tiles), 1/1"] = (lambda m: {**F, "scans": "fp8", "index": U},)
v["FP8 tiles alone (M4 on FP4 tiles), 1/2"] = (lambda m: {**F, "scans": "fp8", "index": U, "scan8": 2.0},)
v["33 own units and FP8 tiles 1/1 (study)"] = (F,)
v["100 own units, no FP8 tiles"] = (idx(1.64, 0.82),)
table(v, (F,), show=6)
