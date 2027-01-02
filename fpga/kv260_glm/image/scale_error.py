#!/usr/bin/env python3
"""What the FP32 global scale of the published 4-bit build costs in our circuits, on made-up weights: python3 scale_error.py [experts per row of the table].

For weights of several distributions it makes the published build (testdata.py, after the source of compressed-tensors) and then, for each way to bring it into our
format, measures root-mean-square errors, all relative to the size of the thing itself:
  to the published weights, to the original weights, and of the output of whole experts, down (silu(gate x) * (up x)), with exact arithmetic in between.
Ways: published (as the vendor's software calculates), round, factor (mkimage.py --scale), own (our quantiser on the original 16-bit weights).
The weights are NOT those of GLM-5.3-Flash. How far a real global scale lies from a power of two differs from expert to expert; here it comes from the largest
of the made-up weights."""
import sys

import numpy as np

import fp4
import testdata

D, W, GROUP = 1024, 512, 16


def draw(kind, rng, r, c):
    x = {"Gauss": lambda: rng.normal(size=(r, c)), "Laplace": lambda: rng.laplace(size=(r, c)) / 2**.5,
         "Student t, 5": lambda: rng.standard_t(5, (r, c)) * (3 / 5) ** .5,
         "Gauss, rows and columns vary": lambda: rng.normal(size=(r, c)) * np.exp(rng.normal(0, .4, (r, 1))) * np.exp(rng.normal(0, .4, (1, c)))}[kind]()
    return (x * 0.012).astype(np.float32)


def rms(a, b):
    return float(np.sqrt(((a - b) ** 2).sum() / (b**2).sum()))


def out(w, x):
    g, u = x @ w["gate"].T, x @ w["up"].T
    return (g / (1 + np.exp(-g)) * u) @ w["down"].T


def one(kind, rng):
    w = {m: draw(kind, rng, *((D, W) if m == "down" else (W, D))).astype(np.float64) for m in ("gate", "up", "down")}
    w = {m: testdata.st_read.to_float(testdata.bf16(x), "BF16").astype(np.float64) for m, x in w.items()}
    x = rng.normal(size=(64, D)) * 4                               # gate sums of a size at which silu is neither straight nor switched off
    top = {"gate": max(np.abs(w["gate"]).max(), np.abs(w["up"]).max()), "down": np.abs(w["down"]).max()}
    top["up"] = top["gate"]
    k = {m: int(np.floor(np.log2(448 * 6 / t))) for m, t in top.items()}
    ways = {n: {} for n in ("published", "round", "factor", "own")}
    err = []
    for m, v in w.items():
        g = np.float32(448 * 6 / np.float32(top[m]))
        p, s = testdata.nvfp4(v, g)
        ways["published"][m] = fp4.nvfp4_values(p, s, g)
        ours, _, _ = fp4.convert(s, g, k[m], False)
        ways["round"][m] = fp4.values(p, ours, k[m])
        q = fp4.E4M3_INT[ours] * 2.0**-k[m] * float(g) / fp4.E4M3_INT[s] - 1
        err.append(np.abs(q).max())
        ours, f, _ = fp4.convert(s, g, k[m], m != "gate")
        ways["factor"][m] = fp4.values(p, ours, k[m]) * f
        p, s, _ = fp4.quantise(v, k[m])
        ways["own"][m] = fp4.values(p, s, k[m])
    y = out(w, x)
    z = out(ways["published"], x)
    allw = lambda a: np.concatenate([a[m].ravel() for m in w])
    return {n: (rms(allw(a), allw(ways["published"])), rms(allw(a), allw(w)), rms(out(a, x), z), rms(out(a, x), y)) for n, a in ways.items()}, max(err)


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 12
    print(f"{n} experts of {D} x {W} per distribution; per cent, mean over the experts\n")
    print("| Weights | Way | weights: from the published | weights: from the original | output: from the published | output: from the original |\n|---|---|---|---|---|---|")
    worst, total = 0, {}
    for i, kind in enumerate(("Gauss", "Laplace", "Student t, 5", "Gauss, rows and columns vary")):
        rng, got = np.random.default_rng(100 + i), []
        for _ in range(n):
            r, e = one(kind, rng)
            got.append(r)
            worst = max(worst, e)
        for way in got[0]:
            a = np.mean([g[way] for g in got], 0)
            total.setdefault(way, []).append(a)
            print(f"| {kind} | {way} | " + " | ".join(f"{100 * x:.2f}" for x in a) + " |")
    for way, a in total.items():
        print(f"| mean of the four | {way} | " + " | ".join(f"{100 * x:.2f}" for x in np.mean(a, 0)) + " |")
    print(f"\nlargest error of a single scale by rounding: {100 * worst:.2f} % (half a step of E4M3 is at most 1/17 = 5.88 %)")


if __name__ == "__main__":
    main()
