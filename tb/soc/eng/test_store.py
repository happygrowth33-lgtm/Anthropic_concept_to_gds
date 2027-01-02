"""chan_store: what the strip of one channel does to the store of the down results, layer after layer, and the runs.

A layer has lots (one expert, up to `rows` tokens, rows numbered on from lot to lot); up to `work` of them are open at the same time, a tile writes one group of all rows of
a lot, then another group of the same or of another lot. When all lots of a token are written, eng_reduce reads group 0 of all its rows, then group 1 and so on, one token
after the other. Rows are used again two layers later. The bench keeps the order of this list, see tb_store.sv.
"""
import os
import numpy as np
from pathlib import Path

ID_W, GD_W = 13, 4
FIXED = dict(gd=4, rows=4, work=2, lots=8, layers=4, k=4, mixed=0, far=(20, 60), dmin=30, burst=1.0, plus={})
SLOW = dict(wstop=600, rstop=300, wrun=600, rrun=700)
SCENARIOS = {
    "small": dict(),                                                                    # model A on the small die: one word for each row
    "m4": dict(gd=14, rows=32, work=3, lots=10, layers=3),
    "v41f": dict(gd=10, rows=32, work=3, lots=12, layers=3, k=6),
    "m4_real": dict(gd=14, rows=14, work=2, lots=24, layers=3),                         # lots as M4 has them, 11 tokens on average, and two tiles
    "v41f_real": dict(gd=10, rows=16, work=2, lots=24, layers=3, k=6),
    "widest": dict(gd=16, rows=32, work=2, lots=8, layers=3, k=8),                      # a term of 8,192 numbers: 4 places of HBM each way
    "m4_slow": dict(gd=14, rows=32, work=6, lots=12, layers=3, plus=SLOW),              # memory busy with the ring: lines fill up
    "v41f_slow": dict(gd=10, rows=32, work=8, lots=12, layers=3, k=6, plus=SLOW),
    "odd": dict(gd=5, rows=32, work=4, lots=10, layers=3, plus=SLOW),                   # the last word of a row has one group: it is the first and the last one of its word
    "odd13": dict(gd=13, rows=16, work=6, lots=12, layers=3, k=6, plus=SLOW),
    "gd1": dict(gd=1, rows=32, work=4, lots=12, layers=4, plus=SLOW),
    "gd2": dict(gd=2, rows=8, work=6, lots=20, layers=4, plus=SLOW),
    "gd3": dict(gd=3, rows=32, work=8, lots=16, layers=4, plus=SLOW),
    "mixed": dict(gd=14, rows=32, work=8, lots=12, layers=3, mixed=1, plus=SLOW),       # groups in any order: some from flash, some by way of the ring
    "mixed_small": dict(gd=4, rows=4, work=8, lots=60, layers=6, mixed=1, plus=SLOW),
    "short": dict(gd=8, rows=3, work=8, lots=60, layers=4, k=8, mixed=1, plus=dict(wstop=2000, wrun=300)),
    "at_once": dict(gd=5, rows=8, work=4, lots=24, layers=4, far=(0, 4), dmin=0, plus=SLOW),        # the read right behind the last write of its row
    "at_once4": dict(gd=4, rows=8, work=8, lots=40, layers=4, far=(0, 4), dmin=0, mixed=1, plus=SLOW),
    "slow_eater": dict(gd=14, rows=32, work=3, lots=8, layers=2, plus=dict(eat=40, lat=300, spread=300)),
    "seldom": dict(gd=6, rows=5, work=3, lots=10, layers=2, plus=dict(gap=950)),
}


def play_list(o, r):
    """-> [(op, address, line that must have been sent, answers that must have come)]"""
    out, reads_before = [], []                                          # reads up to the end of each layer
    n_reads = 0
    gd = o["gd"]
    for la in range(o["layers"]):
        # lots and their tokens
        lots, row, terms = [], 0, {}
        n_tok = max(1, round(o["lots"] * o["rows"] * 0.8 / (o["k"] * 0.6)))
        for q in range(o["lots"]):
            free = [t for t in range(n_tok) if len(terms.get(t, [])) < o["k"]]
            size = o["rows"] if r.random() < 0.6 else int(r.integers(1, o["rows"] + 1))
            toks = r.permutation(free)[:size]
            if not len(toks): break
            for i, t in enumerate(toks): terms.setdefault(int(t), []).append((q, row + i))
            order = list(r.permutation(gd)) if o["mixed"] else list(range(gd))
            lots.append(dict(row=row, n=len(toks), left=[(int(g), i) for g in order for i in range(len(toks))], done=None))
            row += len(toks)
        assert row <= 1 << ID_W
        gate = reads_before[la - 2] if la >= 2 else 0
        opened, nxt, ready, cur, queue = [], 0, [], None, []
        waiting = {t: {q for q, _ in v} for t, v in terms.items()}
        while nxt < len(lots) or opened or waiting or queue or ready:
            while nxt < len(lots) and len(opened) < o["work"]: opened.append(nxt); nxt += 1
            for t, at in list(ready):
                if len(out) >= at or not opened:                        # a token whose sums may be formed: its reads stand in the queue of the reducer
                    ready.remove((t, at))
                    dep = max(lots[q]["done"] for q, _ in terms[t])
                    v = [terms[t][i] for i in r.permutation(len(terms[t]))]
                    queue += [(1, la % 2 << ID_W + GD_W | rw << GD_W | g, dep, 0) for g in range(gd) for _, rw in v]
            if queue and (not opened or r.random() < 0.5):
                for _ in range(int(r.integers(1, 12))):
                    if queue: out.append(queue.pop(0)); n_reads += 1
                continue
            if not opened:
                assert ready or not waiting, "bench: tokens left"
                continue
            if cur is None or cur not in opened or r.random() > o["burst"] * 0.9: cur = opened[int(r.integers(len(opened)))]
            lt = lots[cur]
            g, i = lt["left"].pop(0)
            out.append((0, la % 2 << ID_W + GD_W | lt["row"] + i << GD_W | g, -1, gate))
            if i == lt["n"] - 1 and r.random() < 0.7: cur = None        # the next group of another lot
            if not lt["left"]:
                lt["done"] = len(out) - 1
                opened.remove(lots.index(lt))
                for t, v in list(waiting.items()):
                    v.discard(lots.index(lt))
                    if not v:
                        del waiting[t]
                        ready.append((t, len(out) + int(r.integers(o["far"][0], o["far"][1] + 1))))
        reads_before.append(n_reads)
    return out


def play(exe, name, seed, over, simulate, quiet=False):
    """-> good; quiet: the first message of the bench, or nothing"""
    o = {**FIXED, **SCENARIOS[name]}
    plus = {**o["plus"], "gd": o["gd"], "dmin": o["dmin"], **over}
    r = np.random.default_rng([seed, *name.encode()])
    L = play_list(o, r)
    # the reference watches itself: every group of a row is written once before it is read, each read once
    seen, rd = {}, {}
    for op, a, dep, _ in L:
        if op == 0: seen[a] = seen.get(a, 0) + 1
        else:
            rd[a] = rd.get(a, 0) + 1
            assert rd[a] == seen[a] and L[dep][0] == 0
    assert rd == seen
    work = Path(exe).parent / "runs" / f"{name}_{seed}_{os.getpid()}"
    work.mkdir(parents=True, exist_ok=True)
    (work / "play.txt").write_text("".join("%d %d %d %d\n" % x for x in L))
    text = simulate(exe, work, {**plus, "seed": seed})
    good = "END good" in text and "%Error" not in text and "Assertion failed" not in text
    lines = [x.strip() for x in text.splitlines()]
    if quiet: return "" if good else next((x for x in lines if x.startswith("WRONG") or "Error" in x or "Assertion" in x), "no end")
    keep = [x for x in lines if x.startswith("COUNT")] + ([] if good else [x for x in lines if x.startswith("WRONG") or "Error" in x or "Assertion" in x][:4])
    print(f"{'ok  ' if good else 'FAIL'} store {name} {seed}: " + " | ".join(keep)[:900], flush=True)
    return good
