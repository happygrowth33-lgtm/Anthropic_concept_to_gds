#!/usr/bin/env python3
"""RAM of the expert engine for one stack: what each model needs, and what the RTL has with the parameters of the product.

  python tb/engine/sizes.py            writes results/engine_ram.json
The activation RAMs replace those of the bench of m4_slice, 16 x 2 x 32 x 2,048 x 72 bits.
"""
import json
import os
from pathlib import Path

from run import PRODUCT, ROOT

NCH, ROWS = PRODUCT["NCH"], PRODUCT["ROWS"]
TOK_W, K_W, E_W, LN_W, Q_W, ROW_W = 10, 3, 7, 7, 3, 5         # eng_pkg.sv
ID_W = TOK_W + K_W
# hidden, expert hidden, choices, tokens of a layer, spaces for gate+up and down inputs over both makers
MODELS = {"m4": (7168, 5120, 4, 1024, 2, 4), "v41f": (5120, 2304, 6, 768, 4, 6)}

built = {
    "lists: table of the chains": 2 * 2**E_W * (TOK_W + 1 + ID_W),
    "lists: a choice, its gate, link or row": 2 * 2**ID_W * (17 + ID_W),
    "lists: experts left per token": 2 * 2**TOK_W * (K_W + 1),
    "tokens of the lots in work": 2**(Q_W + ROW_W) * ID_W,
    "activation store of a layer": 2**(TOK_W + LN_W) * 288,
    "activations beside the tiles": NCH * ROWS * 2**PRODUCT["XA_W"] * 72,
    "rows of results behind the tiles": NCH * 2 * 2 * ROWS * (4 * 8 * 58 + 1 + Q_W + 6 + ROW_W),
    "down results back from the store": NCH * 2**PRODUCT["BUF_LG"] * 512,
}
res = {"built_bits": built, "built_total_mbit": round(sum(built.values()) / 1e6, 2), "before_mbit": round(16 * 2 * 32 * 2048 * 72 / 1e6, 1), "needed": {}}
for m, (hid, inter, k, tokens, s, q) in MODELS.items():
    words = (s * hid + q * inter) // 16
    rows = tokens * k // 4                                      # choices that fall on one of four stacks, on average
    res["needed"][m] = {
        "activation_store_mbit": round(tokens * hid // 16 * 72 / 1e6, 1),
        "words_per_row_beside_a_tile": words, "beside_the_tiles_mbit": round(NCH * ROWS * words * 72 / 1e6, 1),
        "store_of_down_results_mbyte_per_layer": round(rows * hid * 2 / 1e6, 1),
    }
path = Path(os.environ.get("RESULTS", ROOT / "results")) / "engine_ram.json"
path.write_text(json.dumps(res, indent=1) + "\n")
print(json.dumps(res, indent=1))
