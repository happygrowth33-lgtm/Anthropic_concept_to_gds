"""Which HBM port does a 4 KiB block go to? Worst load of a port for strided and for random choices, two hashes. Read only, light."""
import numpy as np
def gf(a, k):                                                           # times x**k in GF(16), x^4 + x + 1
    a = a.copy()
    for _ in range(k):
        a = ((a << 1) & 15) ^ (3 * (a >> 3 & 1))
    return a
def plain(b):  return b & 15
def fold(b):                                                            # exclusive or of all groups of four bits
    p = b & 15
    for i in range(1, 7): p = p ^ (b >> 4 * i & 15)
    return p
def mix(b):                                                             # the same, group i turned i times
    p = b & 15
    for i in range(1, 7): p = p ^ gf(b >> 4 * i & 15, i)
    return p
rng = np.random.default_rng(1)
N = 256
for name, f in (("lowest four bits", plain), ("fold", fold), ("fold with turning", mix)):
    b = np.arange(1 << 12, dtype=np.int64)
    pairs = set(zip((b >> 4).tolist(), f(b).tolist()))
    assert len(pairs) == len(b), "two blocks at one place"
    worst = []
    for s in range(1, 4097):
        load = [np.bincount(f(int(o) + s * np.arange(N, dtype=np.int64)), minlength=16).max() * 16 / N for o in rng.integers(0, 1 << 24, 3)]
        worst.append(np.mean(load))
    worst = np.array(worst)
    r = [np.bincount(f(np.sort(rng.choice(1 << 15, N, replace=False).astype(np.int64))), minlength=16).max() * 16 / N for _ in range(200)]
    print(f"{name:20s} busiest of 16 ports against even load, {N} blocks: strides 1..4096 mean {worst.mean():.2f}, strides above 1.5: {(worst > 1.5).sum()}, above 3: {(worst > 3).sum()}, first bad {np.nonzero(worst > 3)[0][:8] + 1}; random blocks {np.mean(r):.2f}")
