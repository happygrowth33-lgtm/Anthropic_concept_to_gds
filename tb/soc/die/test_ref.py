#!/usr/bin/env python3
"""Tests the reference of the small compute die itself (tools/soc/soc_ref.py with the tables of mktable.py), before anything is compared with it.

  python test_ref.py [--model demo_a] [--waves 1] [--steps 1] [--layers 1] [--only NAME ..]

1. What the loader has not written holds rubbish: other rubbish must not change a single write or token.
2. The records may run in any order that the counters allow: other orders must not change them either.
3. Every planted mistake, in the table or in the memory, must show: other writes, other tokens, or the reference says that a step stands still."""
import argparse
import hashlib
import sys

import numpy as np

sys.dont_write_bytecode = True
import prep                                                             # noqa: E402
from prep import U, soc_ref                                             # noqa: E402


def sums(r):
    """what a play has done: writes sorted by place, tokens"""
    w = sorted((s, no, tuple(node), d, h, int(a), hashlib.md5(np.ascontiguousarray(b).tobytes()).hexdigest()) for s, no, node, d, h, a, b in r.log.writes)
    return w, sorted(tuple(map(str, k)) for k in r.log.tokens)


def differs(a, b):
    n = len(set(a[0]) ^ set(b[0])), len(set(a[1]) ^ set(b[1]))
    return f"{n[0]} writes, {n[1]} tokens" if any(n) else ""


def first(t, kind, n=0): return [e for e in t.entries if e["kind"] == kind][n]


def field(kind, n, name, by):
    def go(t, m):
        f = first(t, kind, n)["f"]
        f[name] = f.get(name, 0) + by
    return go


def mask(kind, n, xm):
    def go(t, m): first(t, kind, n)["xm"] = xm
    return go


def byte(kind, n, name, off=5):
    """one bit of the memory at the address that field `name` of a record gives"""
    def go(t, m):
        u = first(t, kind, n)["f"][name]
        m.half[0, 0][u * 64 + off] ^= 4
    return go


def page(t, m): m.flash[0, 0][:, :, 100:200] ^= 1


def resident(t, m):
    """an expert that lies in HBM"""
    at = t.die.ring_words + np.arange(64)
    m.half[0, 0].reshape(-1, 256)[t.die.block(1, at // 16) * 16 + at % 16, 40:200] ^= 1


def swap(t, m):
    """two records of a tile change places in the table"""
    i = next(i for i, e in enumerate(t.entries) if e["kind"] == "tile_mat")
    t.entries[i]["f"]["dest"], t.entries[i + 1]["f"]["dest"] = t.entries[i + 1]["f"]["dest"], t.entries[i]["f"]["dest"]


PLANTED = {
    "a bit of a weight": byte("tile_mat", 0, "base"),
    "a bit of a list of blocks": byte("tile_att", 0, "list", 0),
    "bytes of flash pages": page,
    "bytes of a resident expert": resident,
    "exponent of a result one higher": field("tile_mat", 0, "rexp", 1),
    "exponent of an attention one higher": field("tile_att", 0, "rexp", 1),
    "operands read one word further": field("tile_mat", 0, "xbase", 4),
    "results stored one block further": field("tile_mat", 0, "dest", 64),
    "destinations of two records exchanged": swap,
    "a wait for one more than ever comes": field("vec_run", 2, "wait_val", 1),
    "an ADD to the wrong counter": field("tile_mat", 0, "add_cnt", 40),
    "a record for one column only": mask("tile_mat", 0, 2),
    "activations of the wrong place": field("eng_layer", 0, "abase", 4),
    "sums stored one token further": field("eng_layer", 0, "sbase", 8),
    "one part of the tile's matrix left out": field("tile_mat", 0, "beats1", -1),
    "sources of an attention shifted by a block": field("tile_att", 1, "nfirst", 1),
}


def no_wait(t, m):
    e = first(t, "tile_mat", 2)
    e["f"]["wait_cnt"], e["patches"] = 0, [p for p in e["patches"] if p[0] != "wait_val"]


EARLY = {
    "an ADD that counts two": field("tile_mat", 0, "add_val", 1),
    "a record that no longer waits": no_wait,
}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--model", default="demo_a")
    a.add_argument("--waves", type=int, default=1)
    a.add_argument("--steps", type=int, default=1)
    a.add_argument("--layers", type=int, default=1)
    a.add_argument("--only", nargs="*")
    a = a.parse_args()
    make = lambda **k: prep.make(a.model, a.waves, a.steps, 1, a.layers or None, **k)
    wrong, name = 0, f"{a.model}, {a.waves} waves, {a.steps} steps, {a.layers or 'all'} layers"
    clean = make()
    good = sums(clean)
    print(f"{name}: {len(clean.t.entries)} records, {len(good[0])} writes, {len(good[1])} tokens", flush=True)
    if not a.only:
        for s in (7, 8):
            d = differs(good, sums(make(rubbish=s)))
            wrong += bool(d)
            print(f"other rubbish in unwritten memory (seed {s}): " + ("DIFFERENT: " + d if d else "the same writes and tokens"), flush=True)
        keep = soc_ref.Play
        for s in range(1, 5):
            soc_ref.Play = lambda t, mem, order=None, trace=False: keep(t, mem, s, trace)
            try: d = differs(good, sums(make()))
            finally: soc_ref.Play = keep
            wrong += bool(d)
            print(f"records in another order (seed {s}): " + ("DIFFERENT: " + d if d else "the same writes and tokens"), flush=True)
    for what, change in PLANTED.items():
        if a.only and not any(o in what for o in a.only): continue
        try: d = differs(good, sums(make(change=change)))
        except Exception as e: d = f"refused: {type(e).__name__}: {str(e)[:110]}"
        wrong += not d
        print(f"planted: {what}: {d or 'NOT SEEN'}", flush=True)
    # mistakes that only an order shows in which a record comes too early
    keep = soc_ref.Play
    for what, change in EARLY.items():
        if a.only and not any(o in what for o in a.only): continue
        for s in range(1, 13):
            soc_ref.Play = lambda t, mem, order=None, trace=False: keep(t, mem, s, trace)
            try: d = differs(good, sums(make(change=change)))
            except Exception as e: d = f"refused: {type(e).__name__}: {str(e)[:110]}"
            finally: soc_ref.Play = keep
            if d: break
        wrong += not d
        print(f"planted: {what}: {d + f' (order {s})' if d else 'NOT SEEN in 12 orders'}", flush=True)
    print("ALL AS EXPECTED" if not wrong else f"{wrong} WRONG")
    return wrong


if __name__ == "__main__": sys.exit(bool(main()))
