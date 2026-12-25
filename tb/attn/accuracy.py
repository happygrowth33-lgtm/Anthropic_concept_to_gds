#!/usr/bin/env python3
"""What the FP8 attention costs in accuracy: the exact model of the tile (ref.py, bit for bit the RTL)
against softmax attention in float64. Writes results/attn_accuracy.json.

  unit error    against float64 with the same E4M3 inputs: 3-bit probabilities, integer reference, shifts
  scheme error  against float64 with the real numbers the inputs were rounded from
  both as |o - o_ref| / |o_ref| over the 192 values of a head; 128 heads, 2,048 tokens
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import ref

ROWS, BLOCKS, NT, NK, NV = 128, 128, 16, 256, 192
C, K = 47274, 25                                    # c / 2**k * 2**18 / 2**12 = log2(e) / 16
OUT = Path(__file__).resolve().parents[2] / "results/attn_accuracy.json"


def quiet_values(rng):
    return rng.normal(0, 1, (BLOCKS * NT, NK))


def aimed(rng, target, sharp=1.0):
    """Keys along a direction common to all heads, so that every head sees about the scores `target` (nats)."""
    kv = quiet_values(rng)
    u = rng.choice([-1.0, 1.0], NK)
    q = u + rng.normal(0, 0.05, (ROWS, NK))
    kv += np.outer(np.asarray(target) * 16 / NK * sharp - kv @ u / NK, u)
    return q, kv


def cases(rng):
    n = BLOCKS * NT
    yield "random scores, standard deviation 1 nat", (rng.normal(0, 1, (ROWS, NK)), quiet_values(rng))
    yield "random scores, 2 nats", (rng.normal(0, 2, (ROWS, NK)), quiet_values(rng))
    yield "random scores, 4 nats", (rng.normal(0, 4, (ROWS, NK)), quiet_values(rng))
    top = rng.normal(0, 1.5, n)
    top = np.concatenate([b for b in sorted(top.reshape(-1, NT), key=lambda b: -b.max())])
    yield "best blocks first (order of the block selection), 1.5 nats", aimed(rng, top)
    yield "flat: all tokens alike", (np.zeros((ROWS, NK)) + 1e-9, quiet_values(rng))
    dom = np.zeros(n)
    dom[rng.integers(n)] = 25
    yield "one token 25 nats above all others", aimed(rng, dom)
    yield "maximum rises slowly, 16 nats over all blocks", aimed(rng, np.linspace(-8, 8, n))
    yield "maximum rises in every block, 0.7 nats each", aimed(rng, np.linspace(-44, 44, n))
    yield "maximum rises 3 nats per block", aimed(rng, np.linspace(-192, 192, n))


def stat(e):
    return dict(median=float(np.median(e)), p99=float(np.quantile(e, 0.99)), largest=float(e.max()))


def main(seeds):
    res = {}
    t0 = time.time()
    for seed in range(seeds):
        for name, (q, kv) in cases(np.random.default_rng([20261224, seed])):
            q8, kv8 = ref.to_e4m3(q), ref.to_e4m3(kv)
            clip = float(np.mean((np.abs(q) > 448).mean() + (np.abs(kv) > 448).mean()))
            o, h = ref.attend(q8, kv8.reshape(BLOCKS, NT, NK), [NT] * BLOCKS, C, K)
            o = ref.bf16_float(o)
            fq, fk = ref.E4M3[q8] / 512, ref.E4M3[kv8] / 512
            same, real = ref.attend_float(fq, fk), ref.attend_float(q, kv)
            s = fq @ fk.T / 16
            p = np.exp(s - s.max(1, keepdims=True))
            p /= p.sum(1, keepdims=True)
            size = np.linalg.norm(same, axis=1)
            r = res.setdefault(name, dict(unit=[], scheme=[], tokens=[], rises=[], clipped=[]))
            r["unit"].append(np.linalg.norm(o - same, axis=1) / size)
            r["scheme"].append(np.linalg.norm(o - real, axis=1) / np.linalg.norm(real, axis=1))
            r["tokens"].append(1 / (p ** 2).sum(1))
            r["rises"].append(sum(d > 0 for d, _ in h.log) / ROWS)
            r["clipped"].append(clip)
        print(f"seed {seed}: {time.time() - t0:.0f} s", flush=True)
    out = {}
    for name, r in res.items():
        out[name] = dict(unit_error=stat(np.concatenate(r["unit"])), scheme_error=stat(np.concatenate(r["scheme"])),
                         tokens_that_count=float(np.median(np.concatenate(r["tokens"]))),
                         blocks_that_raise_the_reference=float(np.mean(r["rises"])), inputs_beyond_448=float(np.mean(r["clipped"])))
        u, s = out[name]["unit_error"], out[name]["scheme_error"]
        print(f"{name:62s} unit {u['median']:.4f} / {u['largest']:.4f}   scheme {s['median']:.4f} / {s['largest']:.4f}   "
              f"tokens {out[name]['tokens_that_count']:.1f}, rises {out[name]['blocks_that_raise_the_reference']:.0f}")
    OUT.write_text(json.dumps(dict(
        what="relative error |o - ref| / |ref| of the 192 outputs of a head, over heads and seeds",
        unit_error="reference: float64 softmax with the same E4M3 inputs", scheme_error="reference: float64 softmax with unrounded inputs",
        heads=ROWS * seeds, tokens=BLOCKS * NT, c=C, k=K, command=f"python tb/attn/accuracy.py {seeds}", cases=out), indent=1) + "\n")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 4)
