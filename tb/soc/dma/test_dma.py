"""Tests of the channel's DMA, see run.py."""
import os
from pathlib import Path

import numpy as np
import ref_dma as ref
import run
import traffic

ROOT = run.ROOT


def rng(*key):
    return np.random.default_rng([20261226, *key])


def folder(name):
    w = Path(os.environ.get("WORK", ROOT / "build/soc_dma/work")) / name
    w.mkdir(parents=True, exist_ok=True)
    for f in w.glob("*"):
        f.unlink()
    return w


def one(sim, seed, params, n=40, weights=True, hard=False, windows=False, **plus):
    """A random plan with this seed -> (what is wrong, numbers of the run)."""
    r = rng(seed)
    pl, bl = params.get("PL_LG", 5), params.get("BLK_LG", 3)
    ring = 1 << params.get("HA_W", 13)
    row = 1 << pl + bl
    cap = 1 << 24 if r.integers(3) else row * 64
    keep = bool(plus.get("keep", r.integers(4) > 0))
    tprog, terase, tr = plus.pop("tprog", 2000), plus.pop("terase", 5000), plus.pop("tr", 300)
    mem = ref.Memories(pl, bl, cap, keep)
    wins = []
    if windows:
        t = int(r.integers(200, 4000))
        for _ in range(400):
            long = int(r.choice([300, 1500, tprog + 2500, tprog + terase + 2500, 30000, 60000]))
            end = t + long
            wins.append((t, end, end if r.integers(5) else t + int(r.integers(1, long))))
            t = end + int(r.integers(200, 12000))
    hi = (1 << 20) + 4096                               # behind the lists
    p, still = traffic.random_plan(r, mem, ring, n, windows=wins, hi=hi)
    used = sorted({pg for c in p.cmds if not c.write for pg, _ in c.pages()})
    written = sorted({pg for c in p.cmds if c.write for pg, _ in c.pages()})
    lost = set(int(x) for x in r.choice(used, min(3, len(used)), replace=False)) if used and r.integers(2) else set()
    pfail = {int(x): 1 for x in r.choice(written, min(2, len(written)), replace=False)} if written and r.integers(2) else {}
    mem.lost, mem.pfail, mem.words = lost, dict(pfail), dict(p.hbm)
    parts = traffic.stream(r, still if still + 4 * 35 * 4 < cap else 0, 6) if weights else []
    work = folder(f"{plus.pop('name', 'copies')}_{seed}")
    ref.write_test(work, p.cmds, parts, wins, lost, pfail, p.hbm)
    s = dict(seed=seed + 1, lo=ring, hi=hi, tr=tr, tprog=tprog, terase=terase, cap=cap, keep=int(keep), **{k + str(i): v[i] for k, v in traffic.SHAPE.items() for i in range(2)})
    if hard:
        s |= dict(stall=int(r.choice([0, 100, 600])), wstall=int(r.choice([0, 100, 700])), retry=int(r.choice([0, 200])), cecc=int(r.choice([0, 100])), shuffle=int(r.integers(2)),
                  hstop=int(r.choice([0, 3, 10])), wstop=int(r.choice([0, 3])), full=int(r.choice([0, 0, 200])), hot=int(r.choice([0, 0, 40])), units=int(r.choice([4, 16, 64])), lat=int(r.choice([20, 100])),
                  hlat=int(r.choice([20, 150])), rate=int(r.choice([64, 192, 256])))
    s |= plus
    code, text = run.simulate(sim, work, **s)
    if code or "Error" in text or "%Error" in text:
        return [f"the simulation ended with {code}: " + " | ".join(text.splitlines()[-6:])], {}
    bad = ref.judge(work, mem, p.cmds, wins, ring, lo=ring, hi=hi)
    seen = [ln.split() for ln in (work / "seen.out").read_text().splitlines()]
    num = next(list(map(int, s[1:])) for s in seen if s[0] == "N")
    info = dict(zip(("cycles", "senses", "programs", "erases", "hbm_writes", "hbm_reads", "most_per_plane"), num), commands=len(p.cmds), errors=sum(s[0] == "E" for s in seen),
                pages=sum(len(c.pages()) for c in p.cmds), words=int(next(s for s in seen if s[0] == "V")[3]))
    if not bad and not os.environ.get("KEEP"):
        for f in work.glob("*"):
            f.unlink()
        work.rmdir()
    return bad, info


def copies(params, defines, seeds):
    """All commands, against the reference."""
    sim = run.build(params, defines)
    total = 0
    for s in seeds:
        for name, more in (("plain", {}), ("hard", dict(hard=True)), ("window", dict(windows=True)), ("hard_window", dict(hard=True, windows=True))):
            bad, info = one(sim, s, params, name=name, weights="DMA_BEH" not in defines, **more)
            print(f"{name:12s} seed {s}: {'ok' if not bad else 'WRONG'}  {info}", flush=True)
            for b in bad[:8]:
                print("    " + b, flush=True)
            total += bool(bad)
    return total


def weights_only(sim, name, seed, parts, hard, **plus):
    """Parts of experts without any command. -> (what is wrong, words of 256 bytes, cycles from the first to the last)"""
    r = rng(77, seed)
    work = folder(f"{name}_{seed}")
    ref.write_test(work, [], traffic.stream(r, 4096, parts, late=0.6))
    s = dict(seed=seed + 1, **{k + str(i): v[i] for k, v in traffic.SHAPE.items() for i in range(2)})
    if hard:
        s |= dict(stall=int(r.choice([0, 100, 600])), retry=int(r.choice([0, 200])), cecc=100, shuffle=int(r.integers(2)), hstop=int(r.choice([0, 3, 10])), wstop=int(r.choice([0, 3])), rate=int(r.choice([64, 192, 256])))
    code, text = run.simulate(sim, work, **(s | plus))
    if code or "rror" in text:
        return [f"ended with {code}: " + " | ".join(text.splitlines()[-6:])], 0, 1
    v = [int(x) for x in next(ln for ln in (work / "seen.out").read_text().splitlines() if ln[0] == "V").split()[1:]]
    bad = [f"rules {v[0]:b}, wrong words {v[1]}, pages missing {v[5]}"] if v[0] or v[1] or v[5] else []
    same = [ln for ln in text.splitlines() if ln.startswith("LOCK")]
    return bad + ([] if same or name != "lock" else ["nothing was compared"]), v[2], v[4] - v[3] + 1


def lock(params, defines, seeds):
    """The strip with a DMA that gets no command beside the strip of before: not one cycle of difference."""
    sim = run.build(params, [*defines, "LOCK"])
    total = 0
    for s in seeds:
        for hard in (0, 1):
            bad, words, span = weights_only(sim, "lock", 2 * s + hard, 24, hard)
            print(f"lock seed {s} hard {hard}: {'ok' if not bad else 'WRONG'}, {words} words in {span} cycles = {words * 256 / span:.1f} GB/s", *bad, sep="\n    " if bad else " ", flush=True)
            total += bool(bad)
    return total
