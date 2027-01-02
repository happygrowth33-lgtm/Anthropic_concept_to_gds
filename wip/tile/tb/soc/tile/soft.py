#!/usr/bin/env python3
"""The bench without a simulator: world.py against the stand-in, first without faults, then with every fault that the stand-in knows.

  python tb/soc/tile/soft.py [first seed] [seeds]        python tb/soc/tile/soft.py faults"""
import sys
import time
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cases as C                                                       # noqa: E402
import stand as S                                                       # noqa: E402
import world as W                                                       # noqa: E402


def play(m, how, seed, fault=None, most=400000):
    w = C.world(m, seed, **how)
    d = S.Stand(m.z, m.me, fault, seed=seed)
    mi = si = None
    while not w.finished:
        mo, so, a, b = w.cycle(mi, si)
        mi, si = d.cycle(mo, so, a, b)
        if w.now >= most: raise W.Fault("too many cycles", w.state())
    for _ in range(50):
        mo, so, a, b = w.cycle(mi, si)
        mi, si = d.cycle(mo, so, a, b)
    w.end_check()
    return w


def one(shape, how, seed, fault=None, **k):
    g = np.random.default_rng([seed, 1])
    me = C.tile(shape, g)
    return play(C.mixed(shape, me, seed, **k), C.HOW[how], seed, fault)


if __name__ == "__main__":
    if sys.argv[1:2] == ["faults"]:
        missed = []
        for f in S.FAULTS:
            found = None
            for seed in range(40):
                shape = ["chip16", "demo", "chip8"][seed % 3]
                try:
                    one(shape, C.MANNERS[seed % 6], 100 + seed, f, n=10, most=600, blocks=5)
                except W.Fault as e:
                    found = f"seed {100 + seed} {shape}: {str(e.args[0])[:110]}"
                    break
            print(f"{'found ' if found else 'MISSED'} {f:14s} {found or ''}", flush=True)
            if not found: missed.append(f)
        print(f"{len(S.FAULTS) - len(missed)} of {len(S.FAULTS)} faults of the stand-in are found", missed)
        sys.exit(bool(missed))
    first, n = (int(x) for x in (sys.argv[1:] + ["1", "12"][len(sys.argv) - 1:])[:2])
    for seed in range(first, first + n):
        t = time.time()
        shape, how = ["chip16", "demo", "chip8"][seed % 3], C.MANNERS[seed % 6]
        w = one(shape, how, seed)
        print(f"seed {seed} {shape} {how}: {len(w.entries)} records, {w.now} cycles, {w.stat} ({time.time() - t:.1f} s)", flush=True)
