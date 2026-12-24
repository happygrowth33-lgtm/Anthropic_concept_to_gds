"""Weights, activations and the expected product for the slice test."""
import os

import numpy as np

SEED = 20261224
CASES = [   # name, int4, outputs, inputs, tokens per pass (cap: ROWS), passes, groups per replay unit
    dict(name="int8_decode", int4=0, dout=64, din=1024, tok=2, rep=1, unit=1, base=0),
    dict(name="int8_replay", int4=0, dout=48, din=1024, tok=99, rep=3, unit=1, base=16),
    dict(name="int4_full", int4=1, dout=128, din=2048, tok=99, rep=1, unit=1, base=32),
    dict(name="int4_unit2", int4=1, dout=128, din=1536, tok=99, rep=2, unit=2, base=64),
    dict(name="int8_corners", int4=0, dout=16, din=1024, tok=99, rep=1, unit=1, base=96),
]


def data(c, rows):
    rng = np.random.default_rng([SEED, c["base"]])
    lo, hi = (-8, 8) if c["int4"] else (-128, 128)
    tok = min(c["tok"], rows)
    if c["name"].endswith("corners"):             # largest magnitudes, no overflow allowed
        w = rng.choice([-128, 127], (c["dout"], c["din"]))
        x = rng.choice([-128, 127], (tok * c["rep"], c["din"]))
        w[0], x[0] = -128, -128
        w[1], w[2] = 127, 127
    else:
        w = rng.integers(lo, hi, (c["dout"], c["din"]))
        x = rng.integers(-128, 128, (tok * c["rep"], c["din"]))
    return w, x, tok


def lane_beats(c, w):
    """Lane p, beat k -> 64 bytes. Outputs are dealt to lanes, inputs run along beats."""
    per = 32 if c["int4"] else 16
    blk = c["din"] // 16
    b = w.reshape(c["dout"] // per, per, blk, 16)
    if c["int4"]:                                 # lane p: outputs 8p..8p+3 low nibble, +4..+7 high
        b = b.reshape(-1, 4, 2, 4, blk, 16)
        b = (b[:, :, 1] & 15) << 4 | (b[:, :, 0] & 15)
    else:
        b = b.reshape(-1, 4, 4, blk, 16) & 255
    return b.transpose(1, 0, 3, 2, 4).reshape(4, -1, 64).astype(np.uint8)


def write_mem(path, depth=1 << 15):
    mem = np.zeros((depth, 64), np.uint8)
    for c in CASES:
        w, _, _ = data(c, 64)
        beats = lane_beats(c, w)
        for p in range(4):
            for k in range(beats.shape[1]):
                page = (c["base"] + k // 64) * 4 + p
                mem[page * 64 + k % 64] = beats[p, k]
    with open(path, "w") as f:
        for row in mem:
            f.write(bytes(row[::-1]).hex() + "\n")


def expected(c, rows):
    """Rows of the result file: for each unit, pass, group, token -> 32 int32."""
    w, x, tok = data(c, rows)
    y = x @ w.T                                    # tokens x outputs
    per = 32 if c["int4"] else 16
    out = []
    for u in range(0, c["dout"] // per, c["unit"]):
        for r in range(c["rep"]):
            for g in range(u, u + c["unit"]):
                for t in range(tok):
                    v = y[r * tok + t, g * per:(g + 1) * per].reshape(4, -1)
                    out.append(np.concatenate([v, np.zeros((4, 8 - v.shape[1]), v.dtype)], 1).reshape(-1))
    return np.array(out), x, tok
