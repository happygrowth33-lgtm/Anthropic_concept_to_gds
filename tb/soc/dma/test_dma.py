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


def one(sim, seed, params, n=40, weights=True, hard=False, windows=False, reset=False, kinds="", many_lost=0, stored=False, big=False, **plus):
    """A random plan with this seed -> (what is wrong, numbers of the run). reset: one in the middle, then as many commands again in other places.
    kinds: see traffic.py; many_lost: pages behind each other that cannot be read; big: also runs of 200 pages; stored: all parts of the weights go through the ring in HBM."""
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
    p, still = traffic.random_plan(r, mem, ring, n, windows=wins, hi=hi, kinds=kinds, big=big, span=3300 if big else 600)
    if reset:
        p.reset(int(r.choice([0, 50, 500, 3000, 20000])))
        traffic.random_plan(r, mem, ring + 1000, n, windows=wins, hi=hi, plan=p)
    parts = []                                          # the stream of weights runs for most of the time: pairs of parts from anywhere in the blocks that nobody writes
    for _ in range((12 if hard else 30) if weights else 0):
        parts += traffic.stream(r, still + 4 * int(r.integers(max(1, row // 4 - 34))), 2, late=1.0 if stored else 0.5)
    soft = {}
    if not reset and r.integers(2):                     # a page that is healthy and comes as lost, once: it is reported, and the program reads it again
        reads = [{pg for pg, _ in c.pages_of(q)} for c in p.cmds if not c.write for q in c.parts() if not c.refused(q, ring, hi)]
        taken = [g for q in reads for g in {pg >> 2 for pg in q}] + 2 * [at + i for k, at, _ in parts for i in range(traffic.SHAPE["pages"][k])]
        once = {g for g in taken if taken.count(g) == 1}                # nobody else reads its group: the lanes always read all four pages of one, so the weights or a neighbour could take the loss away
        for pg in [pg for pg in r.permutation(sorted(set().union(*reads))) if pg >> 2 in once and pg < cap][:2]:
            soft[int(pg)] = 1
            p.add(0, int(pg), ring + 600 + 16 * len(soft), 1)
            p.cmds[-1].after = -2
    used = sorted({pg for c in p.cmds if not c.write for pg, _ in c.pages()} - set(soft))
    written = sorted({pg for c in p.cmds if c.write for pg, _ in c.pages()})
    lost = set(int(x) for x in r.choice(used, min(3, len(used)), replace=False)) if used and r.integers(2) else set()
    if many_lost:
        for i, c in enumerate([c for c in p.cmds if not c.write and len(c.pages(ring, hi)) >= 8][:8]):
            k = max(0, len(c.pages(ring, hi)) - many_lost)                  # the last pages of a command: the lanes still tell of them when its end is asked for
            k = k if i % 2 == 0 else int(r.integers(max(1, k)))
            lost |= {pg for pg, _ in c.pages(ring, hi)[k:k + many_lost]}
    pfail = {int(x): 1 for x in r.choice(written, min(2, len(written)), replace=False)} if written and r.integers(2) else {}
    lost -= set(soft)
    mem.lost, mem.pfail, mem.words, mem.soft = lost, dict(pfail), dict(p.hbm), dict(soft)
    work = folder(f"{plus.pop('name', 'copies')}_{seed}")
    ref.write_test(work, p.cmds, parts, wins, lost, pfail, p.hbm, soft)
    s = dict(seed=seed + 1, lo=ring, hi=hi, tr=tr, tprog=tprog, terase=terase, t_prog=(tprog + tr + WAY) // 64 + 1, cap=cap, keep=int(keep), rows=4, **{k + str(i): v[i] for k, v in traffic.SHAPE.items() for i in range(2)})
    if hard:
        s |= dict(stall=int(r.choice([0, 100, 600])), wstall=int(r.choice([0, 100, 700])), retry=int(r.choice([0, 200])), cecc=int(r.choice([0, 100])), shuffle=int(r.integers(2)),
                  hstop=int(r.choice([0, 3, 10])), wstop=int(r.choice([0, 3])), full=int(r.choice([0, 0, 200])), hot=int(r.choice([0, 0, 40])), units=int(r.choice([4, 16, 64])), lat=int(r.choice([20, 100])),
                  hlat=int(r.choice([20, 150])), rate=int(r.choice([64, 192, 256])))
        s |= dict(link=int(r.choice([0, 0, 100])))
    s |= dict(wlog=ring) | plus
    code, text = run.simulate(sim, work, **s)
    if code or "Error" in text or "%Error" in text:
        return [f"the simulation ended with {code}: " + " | ".join(text.splitlines()[-6:])], {}
    notes = {}
    bad = ref.judge(work, mem, p.cmds, wins, ring, lo=ring, hi=hi, late=20_000 if s.get("link") else 0, some=many_lost > 16, notes=notes)     # a page that is caught by a stop of the link ends later, nobody can foresee that
    seen = [ln.split() for ln in (work / "seen.out").read_text().splitlines()]
    num = next(list(map(int, s[1:])) for s in seen if s[0] == "N")
    info = dict(zip(("cycles", "senses", "programs", "erases", "hbm_writes", "hbm_reads", "most_per_plane"), num), commands=len(p.cmds), errors=sum(s[0] == "E" for s in seen),
                pages=sum(len(c.pages()) for c in p.cmds), words=int(next(s for s in seen if s[0] == "V")[3]), **notes)
    if not bad and not os.environ.get("KEEP"):
        for f in work.glob("*"):
            f.unlink()
        work.rmdir()
    return bad, info


WAY = 4000                                                 # cycles from the start of a page to its program at worst, as long as HBM takes a read after 256 cycles at the latest: measured with `way` and `rewrite`
FAST = dict(tprog=600, terase=1500, tr=200)                # a faster flash: more happens in the same number of cycles


def copies(params, defines, seeds):
    """All commands, against the reference. The first seed with a flash that is only 30 times faster than the real one, the others with an even faster one. KINDS: some of the four only."""
    sim = run.build(params, defines)
    total = 0
    for s in seeds:
        for name, more in (("plain", {}), ("hard", dict(hard=True)), ("window", dict(windows=True)), ("hard_window", dict(hard=True, windows=True))):
            if name not in os.environ.get("KINDS", name).split(","):
                continue
            bad, info = one(sim, s, params, name=name, weights="DMA_BEH" not in defines, **more, **(FAST if s > 1 else {}))
            print(f"{name:12s} seed {s}: {'ok' if not bad else 'WRONG'}  {info}", flush=True)
            for b in bad[:8]:
                print("    " + b, flush=True)
            total += bool(bad)
    return total


def port(params, defines, seeds):
    """The port of HBM: all weights go through the ring and the tiles read them there, reads stand now and then, copies may take all of the port."""
    sim, total = run.build(params, defines), 0
    for s in seeds:
        bad, info = one(sim, s, params, n=25, name="port", stored=True, hstop=10, share=255, **FAST)
        print(f"port, seed {s}: {'ok' if not bad else 'WRONG'}  {info}", *bad[:6], sep="\n    " if bad else " ", flush=True)
        total += bool(bad)
    return total


def first_pages(sim, name, seed, params, **plus):
    """The first pages of a block of every plane in windows that are only just long enough for one erase and one program: the base die lets no more than 16
    planes erase at a time, so the rest has to wait for the next window. -> like one()"""
    r = rng(5000 + seed)
    pl, bl = params.get("PL_LG", 5), params.get("BLK_LG", 3)
    ring, tprog, terase, tr = 1 << params.get("HA_W", 13), 1500, 8000, 300
    mem, p = ref.Memories(pl, bl), None
    p = traffic.Plan(r, mem, ring)
    planes = 1 << pl
    for i in range(3):                                  # all planes, and the page behind each first one
        p.add(1, int(r.integers(1, 1000)) * 3 * (planes << bl) + i * (planes << bl), ring + 4096 * i, planes + int(r.integers(1, 9)), win=1)
    t_prog, t_erase = (tprog + tr + WAY) // 64 + 1, terase // 64 + 1
    wins, t = [], 300
    for _ in range(60):
        long = (t_prog + t_erase + int(r.integers(30, 120))) * 64
        wins.append((t, t + long, t + long))
        t += long + int(r.integers(100, 3000))
    work = folder(f"{name}_{seed}")
    ref.write_test(work, p.cmds, [], wins, hbm=p.hbm)
    code, text = run.simulate(sim, work, **(dict(seed=seed, lo=ring, hi=1 << 21, tr=tr, tprog=tprog, terase=terase, t_prog=t_prog, t_erase=t_erase) | plus))
    if code or "rror" in text:
        return [f"the simulation ended with {code}: " + " | ".join(text.splitlines()[-6:])], {}
    bad = ref.judge(work, mem, p.cmds, wins, ring, lo=ring, hi=1 << 21)
    prog = [[int(x) for x in ln.split()[1:]] for ln in (work / "flash.out").read_text().splitlines() if ln[0] == "P"]
    most = max((sum(a <= t0 < b for _, a, b, e, _ in prog if e) for _, t0, _, e, _ in prog if e), default=0)
    return bad, dict(pages=len(prog), blocks_that_erase_at_once=most)


def reads_in_windows(sim, name, seed, params, **plus):
    """Copies out of the flash with win = 1 beside the weights: an order leaves only while the window stays open for longer than cfg_t_read (assertion a_win of the bench);
    the share is 0 and must not count. -> like one()"""
    r = rng(5500 + seed)
    pl, bl, ring = params.get("PL_LG", 5), params.get("BLK_LG", 3), 1 << params.get("HA_W", 13)
    mem = ref.Memories(pl, bl)
    p = traffic.Plan(r, mem, ring)
    for i in range(4):
        p.add(0, int(r.integers(1000, 100_000)), ring + 4096 * i, int(r.integers(40, 250)), win=1, gap=0)
    wins, t = [], 300
    for _ in range(200):
        long = int(r.choice([100, 700, 1500, 3000, 6000]))
        wins.append((t, t + long, t + long if r.integers(4) else t + int(r.integers(1, long))))
        t += long + int(r.integers(500, 4000))
    work = folder(f"{name}_{seed}")
    ref.write_test(work, p.cmds, traffic.stream(r, 0, 12, late=0.5), wins, hbm=p.hbm)
    code, text = run.simulate(sim, work, **(dict(seed=seed, lo=ring, hi=1 << 21, share=0, only_win=1, t_read=int(r.choice([0, 10, 30])), **{k + str(i): v[i] for k, v in traffic.SHAPE.items() for i in range(2)}) | plus))
    if code or "rror" in text:
        return [f"the simulation ended with {code}: " + " | ".join(text.splitlines()[-6:])], {}
    return ref.judge(work, mem, p.cmds, wins, ring, lo=ring, hi=1 << 21), dict(pages=sum(c.count for c in p.cmds), windows=sum(x[0] <= int(ln.split()[1]) for x in wins for ln in (work / "seen.out").read_text().splitlines() if ln[0] == "N"))


def bunch(sim, name, seed, params, **plus):
    """The link stands still for 8,000 of 16,000 cycles while all planes program: when it goes on, up to 32 answers come at once, and with them the last groups of copies whose pages
    are all lost. These losses wait behind the answers and come right in front of the reply to the question of the DMA (npu_wr_back.sv). Every one must be told all the same."""
    r = rng(6500 + seed)
    pl, bl, ring = params.get("PL_LG", 5), params.get("BLK_LG", 3), 1 << params.get("HA_W", 13)
    mem, row, lost = ref.Memories(pl, bl), 1 << pl + bl, set()
    p = traffic.Plan(r, mem, ring)
    for i in range(2):
        p.add(1, (200 + i) * row, ring + 16384 + 4096 * i, 4 << pl, win=0, gap=0)       # four pages for every plane, beside all the copies that follow
        for k in range(12):
            page, n = 4 * int(r.integers(25 * row)), 4 * int(r.integers(1, 3))
            p.add(0, page, ring + 128 * (12 * i + k), n, gap=0)
            lost |= set(range(page, page + n))
    mem.lost = lost
    work = folder(f"{name}_{seed}")
    ref.write_test(work, p.cmds, [], [], lost, hbm=p.hbm)
    code, text = run.simulate(sim, work, **(dict(seed=seed, lo=ring, hi=1 << 21, share=255, stop=16_000, tprog=8000, terase=1500, tr=200) | plus))
    if code or "rror" in text:
        return [f"the simulation ended with {code}: " + " | ".join(text.splitlines()[-6:])], {}
    return ref.judge(work, mem, p.cmds, [], ring, lo=ring, hi=1 << 21), dict(lost=len(lost), cycles=next(int(ln.split()[1]) for ln in (work / "seen.out").read_text().splitlines() if ln[0] == "N"))


def windows(params, defines, seeds):
    sim, total = run.build(params, defines), 0
    for s in seeds:
        for what, test in (("first pages of blocks in short windows", first_pages), ("reads in short windows", reads_in_windows)):
            bad, info = test(sim, test.__name__, s, params)
            print(f"{what}, seed {s}: {'ok' if not bad else 'WRONG'}  {info}", *bad[:6], sep="\n    " if bad else " ", flush=True)
            total += bool(bad)
    return total


def limits(params, defines, seeds):
    """Beside the weights: with share = s at most ceil(s / 4) groups of four pages are asked for and at most ceil(s / 2) planes are written at a time; 0: nothing starts. In a
    window no share counts, but never more than cfg_open pages without an answer. The numbers come from the flash."""
    sim, total = run.build(params, defines), 0
    pl, bl, ring = params.get("PL_LG", 5), params.get("BLK_LG", 3), 1 << params.get("HA_W", 13)
    planes, row = 1 << pl, 1 << pl + bl
    for s in seeds:
        for share, win, open_ in ((0, 0, 64), (1, 0, 64), (3, 0, 64), (9, 0, 64), (24, 0, 64), (255, 0, 64), (0, 1, 64), (255, 0, 7), (4, 1, 13)):
            r = rng(6000 + s, share, win, open_)
            mem = ref.Memories(pl, bl)
            p = traffic.Plan(r, mem, ring)
            for k in range(2):
                p.add(k, int(r.integers(1, 2000)) * 2 * row + k * row, ring + 4096 * k, int(r.integers(2, 5)) * planes // (4 if share == 1 else 1), win=win, gap=0)
            wins = [(0, 10**7, 10**7)]
            work = folder(f"limits_{s}_{share}_{win}_{open_}")
            ref.write_test(work, p.cmds, [], wins)
            code, text = run.simulate(sim, work, seed=s, lo=ring, tr=300, tprog=2000, terase=100, share=share, open=open_, erases=128, merase=128, limit=20_000 if not share and not win else 200_000)
            seen = [ln.split() for ln in (work / "seen.out").read_text().splitlines()]
            asked = int(next(x for x in seen if x[0] == "M")[1])
            prog = [[int(x) for x in ln.split()[1:]] for ln in (work / "flash.out").read_text().splitlines() if ln[0] == "P"]
            most = max((sum(a <= t0 < b for _, a, b, *_ in prog) for _, t0, *_ in prog), default=0)
            top_r, top_w = (4 * -(-share // 4) if not win else 256), min(open_, -(-share // 2) if not win else planes)
            if share or win:
                bad = [f"ended with {code}"] if code or "rror" in text else ref.judge(work, mem, p.cmds, wins, ring, lo=ring)
            else:
                bad = [] if not asked and not prog and not any(x[0] in "DE" for x in seen) else ["something has started although the share is 0"]
            if asked > top_r or most > top_w:
                bad.append("a limit is broken")
            print(f"share {share}, win {win}, open {open_}, seed {s}: {'ok' if not bad else 'WRONG'}  at most {asked} pages asked for (allowed {top_r}), {most} planes written at a time (allowed {top_w})", *bad[:5],
                  sep="\n    " if bad else " ", flush=True)
            total += bool(bad)
    return total


def resets(params, defines, seeds):
    """A reset of strip, link and channel in the middle of the work: what was answered stands, what was not may be anything, and all goes on afterwards."""
    sim = run.build(params, defines)
    total = 0
    for s in seeds:
        for hard in (False, True):
            bad, info = one(sim, 1000 + s, params, name=f"reset{int(hard)}", n=20, reset=True, hard=hard, windows=bool(s % 2), **FAST)
            print(f"reset seed {s} hard {hard}: {'ok' if not bad else 'WRONG'}  {info}", flush=True)
            for b in bad[:8]:
                print("    " + b, flush=True)
            total += bool(bad)
    return total


def lost(params, defines, seeds):
    """Many pages behind each other that cannot be read. Up to 16 in a row every one has to be told; of more the command has to say that some are missing."""
    sim = run.build(params, defines)
    total = 0
    for s in seeds:
        for many in (5, 16, 100):
            bad, info = one(sim, 3000 + s, params, name=f"lost{many}", n=12, kinds="reads", many_lost=many, big=True, hard=bool(s % 2), **FAST)
            print(f"{many} lost pages behind each other, seed {s}: {'ok' if not bad else 'WRONG'}  {info}", flush=True)
            for b in bad[:8]:
                print("    " + b, flush=True)
            total += bool(bad)
        bad, info = bunch(sim, "bunch", s, params)
        print(f"lost pages behind a bunch of answers, seed {s}: {'ok' if not bad else 'WRONG'}  {info}", *bad[:8], sep="\n    " if bad else " ", flush=True)
        total += bool(bad)
    return total


def order(params, defines, seeds):
    """The words of copies and of weights come through the lanes in one order. A step whose tokens wait for a copy (keys and values out of the flash) must not wait for ever: the copy
    passes only if all weights that were ordered before it find room in the ring without a token. The first run has room for them, the second one has not and has to stand still."""
    sim, total = run.build(params, defines), 0
    ring = 1 << params.get("HA_W", 13)
    for s in seeds:
        for space, comes in ((8000, True), (2400, False)):
            work = folder(f"order_{s}_{space}")
            ref.write_test(work, [ref.Command(0, 4 * 5000 + s, ring + 77, 9, at=300)], [(i & 1, [1024, 1047, 1059, 1082, 1094, 1117][i], 0) for i in range(6)])
            code, text = run.simulate(sim, work, seed=s, lo=ring, ring=space, tokens_after=1, share=64, limit=8000, **{k + str(i): v[i] for k, v in traffic.SHAPE.items() for i in range(2)})
            seen = [ln.split()[0] for ln in (work / "seen.out").read_text().splitlines()]
            good = not code and (("D" in seen and "X" not in seen) == comes)
            print(f"tokens wait for a copy, room in the ring for {space} words, seed {s}: {'the copy comes' if 'D' in seen else 'all stands still'}, {'as expected' if good else 'WRONG'}", flush=True)
            total += not good
    return total


def long(params, defines, seeds):
    """The longest counts: a run of 65,535 pages from flash, a list with items of 128 pages and of 128 groups that ends long before its count, a list of thousands of
    single pages, a run of thousands of pages to flash. Every word that has been written is compared by its check sum."""
    sim, total = run.build(params, defines), 0
    pl, bl, ring = params.get("PL_LG", 5), params.get("BLK_LG", 3), 1 << params.get("HA_W", 13)
    row, at = 1 << pl + bl, 1 << 24
    odd = np.arange(1, 128, 2, dtype=np.uint32)
    for s in seeds:
        r = rng(7000 + s)
        first, word = int(r.integers(1, 5000)) * 4 + 1, ring + int(r.integers(1000))
        items, w = [], word
        for i in range(24):
            grp = int(i % 6 == 5)
            items.append((int(r.integers(1, 100_000)) * 4 + (0 if grp else int(r.integers(4))), w, 127, grp))
            w += 128 * (64 if grp else 16)
        single = [(int(p), word + 16 * i, 0, 0) for i, p in enumerate(r.choice(1 << 20, 4200, replace=False))]
        for name, c in (("run", ref.Command(0, first, word, 65_535, win=1)), ("items", ref.Command(0, 0, at, 65_535, win=1, items=items)), ("single", ref.Command(0, 0, at, 65_535, win=1, items=single)),
                        ("write", ref.Command(1, 100 * row, word, 5 * row + 3, win=1))):
            work = folder(f"long_{name}_{s}")
            ref.write_test(work, [c], windows=[(100, 10**9, 10**9)], hbm=ref.list_words(at, c.items, c.count) if c.items else {})
            code, text = run.simulate(sim, work, seed=s, lo=ring, tr=2000, tprog=300, terase=100, half=1, **({} if c.write else dict(sums=1)))
            seen = [ln.split() for ln in (work / "seen.out").read_text().splitlines()]
            n = c.count if c.items is None else sum((m + 1) * (4 if g else 1) for _, _, m, g in c.items)
            bad = [f"ended with {code}: " + " | ".join(text.splitlines()[-4:])] if code or "rror" in text else [str(x) for x in seen if x[0] in "XE" or x[0] == "D" and x[2] != "0"]
            if not c.write and not bad:
                got = np.array([[int(x) for x in ln.split()] for ln in (work / "hbm.out").read_text().splitlines()], np.int64)
                want_w, want_s = [], []
                for pg, wd, more, grp in ([(c.page, c.word, c.count - 1, 0)] if c.items is None else c.items):
                    for k in range(0, more + 1, 1024):
                        m = min(1024, more + 1 - k)
                        if grp:                         # word 64 g + b: beat b of lanes 0 to 3
                            d = ref.fill(0, np.arange(m * 256, dtype=np.int64) + (pg + 4 * k) * 64).reshape(m, 4, 64, 16).transpose(0, 2, 1, 3).reshape(-1, 64)
                        else:
                            d = ref.fill(0, np.arange(m * 64, dtype=np.int64) + (pg + k) * 64).reshape(-1, 64)
                        want_w.append(wd + (64 if grp else 16) * k + np.arange(len(d)))
                        want_s.append((d * odd).sum(1, dtype=np.uint32))
                want_w, want_s = np.concatenate(want_w), np.concatenate(want_s)
                o = np.argsort(want_w)
                if len(got) != len(want_w) or (got[:, 0] != want_w[o]).any():
                    bad.append(f"{len(got)} words have been written instead of {len(want_w)}, or others")
                elif (got[:, 1] != 1).any() or (got[:, 3] != want_s[o]).any():
                    bad.append(f"{(got[:, 3] != want_s[o]).sum()} words are wrong, {(got[:, 1] != 1).sum()} have been written more than once")
                elif got[:, 2].max() >= next(int(x[3]) for x in seen if x[0] == "D"):
                    bad.append("the answer has come before the last word was written")
            elif not bad:
                bad = ref.judge(work, ref.Memories(pl, bl), [c], [(100, 10**9, 10**9)], ring, lo=ring)
            last = next(int(x[3]) for x in seen if x[0] == "D") if not bad else 0
            print(f"{name}, count {c.count}, {n} pages, seed {s}: {'ok' if not bad else 'WRONG'}" + (f"  {n * 4096 / last:.1f} GB/s in {last} cycles" if last else ""), *bad[:5], sep="\n    " if bad else " ", flush=True)
            total += bool(bad)
            for f in work.glob("*") if not bad else ():
                f.unlink()
    return total


def shares(params, defines, seeds):
    """The firmware changes the share at any moment, also to 0; then nothing may start (assertion a_share of the bench)."""
    sim = run.build(params, defines)
    total = 0
    for s in seeds:
        for shake in (3, 100, 500):
            bad, info = one(sim, 2000 + s, params, name=f"share{shake}", n=20, hard=bool(s % 2), shake=shake, never_win=1, **FAST)
            print(f"share changes {shake} in 1,000 cycles, seed {s}: {'ok' if not bad else 'WRONG'}  {info}", flush=True)
            for b in bad[:8]:
                print("    " + b, flush=True)
            total += bool(bad)
    return total


def ways(work):
    """From the start of a page in the DMA to the begin of its program (or erase) in the flash -> [(cycles, page, win)], longest first. Pages that the flash refused and that went again count from their last start."""
    begun, out = {}, []
    for ln in (work / "seen.out").read_text().splitlines():
        if ln[0] == "B":
            _, pg, t, win = ln.split()
            begun.setdefault(int(pg), []).append((int(t), int(win)))
    for ln in (work / "flash.out").read_text().splitlines():
        if ln[0] == "P":
            pg, t0 = map(int, ln.split()[1:3])
            t, win = max((x for x in begun.get(pg, []) if x[0] < t0), default=(t0, 0))
            out.append((t0 - t, pg, win))
    return sorted(out, reverse=True)


def behind(work, wins):
    """How many cycles behind the end of its window every program (or erase) of a window has ended, 0 if it was in time; the window is the one in which the DMA has started the page"""
    begun, out = {}, []
    for ln in (work / "seen.out").read_text().splitlines():
        if ln[0] == "B" and ln.split()[3] != "0":
            begun.setdefault(int(ln.split()[1]), []).append(int(ln.split()[2]))
    for ln in (work / "flash.out").read_text().splitlines():
        if ln[0] == "P":
            pg, t0, t1 = map(int, ln.split()[1:4])
            t = max((x for x in begun.get(pg, []) if x < t0), default=None)
            if t is not None:
                out.append(max(0, t1 - max((z for a, _, z in wins if a <= t), default=t1)))
    return out


def way(params, defines, seeds):
    """How long a page of a window is on its way at worst, and what that costs the tiles: 512 pages in one long window, all lanes busy, while the port of HBM is as full as it can be:
    with weights that go into the ring at the full rate of the flash, with tiles that read the ring without end, with both. The reserve in cfg_t_prog has to be longer than this way
    (and one read of the flash). FAULT=<number>: with a planted fault of mutate.py."""
    sim = run.build(params, defines)
    pl, bl, ring, total = params.get("PL_LG", 5), params.get("BLK_LG", 3), 1 << params.get("HA_W", 13), 0
    row, fault = 1 << pl + bl, int(os.environ.get("FAULT", 0))
    for s in seeds:
        for name, n_parts, more in (("nothing else at the port", 0, {}), ("weights into the ring at full rate", 40, dict(rows=0)), ("tiles read the ring without end", 6, dict(rows=1, lots=60)), ("both", 40, dict(rows=1, lots=3))):
            for copy in (0, 1):
                if not copy and not n_parts:
                    continue
                r, mem = rng(8000 + s, n_parts), ref.Memories(pl, bl)
                p = traffic.Plan(r, mem, ring)
                if copy:
                    p.add(1, 300 * row, ring + 65536, 2 * row, win=1, gap=0)
                parts = []
                while len(parts) < n_parts:
                    parts += traffic.stream(r, 4 * int(r.integers(1000)), 2, late=0.0)
                work = folder(f"way_{s}")
                ref.write_test(work, p.cmds, parts, [(10, 1 << 40, 1 << 40)])
                code, text = run.simulate(sim, work, seed=s, lo=ring, hi=1 << 21, share=255, fault=fault, **more, **FAST, **{k + str(i): v[i] for k, v in traffic.SHAPE.items() for i in range(2)})
                bad = [f"ended with {code}: " + " | ".join(text.splitlines()[-6:])] if code or "rror" in text else ref.judge(work, mem, p.cmds, [(10, 1 << 40, 1 << 40)], ring, lo=ring, hi=1 << 21)
                total += bool(bad)
                if bad:
                    print(f"{name}, seed {s}: WRONG", *bad[:5], sep="\n    ", flush=True)
                    continue
                seen = [ln.split() for ln in (work / "seen.out").read_text().splitlines()]
                k, v, n = (next([int(x) for x in ln[1:]] for ln in seen if ln[0] == c) for c in "KVN")
                w = [x for x, _, _ in ways(work)]
                end = max([int(ln[3]) for ln in seen if ln[0] == "D"], default=0)
                print(f"{name}, {'512 pages written' if copy else 'no copy'}, seed {s}: ok  " + (f"way of a page: longest {w[0]}, middle {w[len(w) // 2]} cycles; written in {end} cycles; " if copy else "")
                      + f"reads of the ring {k[0]}, places that a copy got while the strip wanted one {k[1]}, a read waits up to {k[2]} cycles at HBM, whole run {n[0]} cycles, words of weights {v[2]} until {v[4]}", flush=True)
    return total


def rewrite_one(sim, s, win, params, name=None, flash=FAST, lengths=(6000, 12_000, 30_000), notes=None, **more):
    """Two times 512 pages out of HBM into the blocks they came from -> what is wrong, a line about the run. notes: gets the ways of the pages of windows and how far their programs end behind the window"""
    pl, bl, ring = params.get("PL_LG", 5), params.get("BLK_LG", 3), 1 << params.get("HA_W", 13)
    row, r, mem = 1 << pl + bl, rng(7000 + s, win), ref.Memories(pl, bl)
    p = traffic.Plan(r, mem, ring)
    first = int(r.integers(1, 1000)) * row
    for _ in range(2):                                      # the same blocks two times: the second time out of the spare ones
        p.add(0, first, ring, row, gap=0)
        p.add(1, first, ring, row, win=win, gap=0)
    p.add(0, first, ring + 32 * row, row, gap=0)
    wins, t = [], 500
    for _ in range(400):
        long = int(r.choice(lengths))
        wins.append((t, t + long, t + long))
        t += long + int(r.integers(500, 8000))
    parts = []
    for _ in range(60):
        parts += traffic.stream(r, first + 4 * int(r.integers(max(1, row // 4 - 34))), 2, late=0.5)
    work = folder(name or f"rewrite_{s}_{win}")
    ref.write_test(work, p.cmds, parts, wins)
    plus = dict(seed=s, lo=ring, hi=1 << 21, share=int(r.choice([8, 64, 255])), retry=int(r.choice([0, 100])), shuffle=int(r.integers(2)), stall=int(r.choice([0, 100])), rows=4)
    code, text = run.simulate(sim, work, **plus, **flash, **{k + str(i): v[i] for k, v in traffic.SHAPE.items() for i in range(2)}, **more)
    if code or "rror" in text:
        return [f"ended with {code}: " + " | ".join(text.splitlines()[-6:])], ""
    bad = ref.judge(work, mem, p.cmds, wins, ring, lo=ring, hi=1 << 21)
    seen = [ln.split() for ln in (work / "seen.out").read_text().splitlines()]
    v = next([int(x) for x in x[1:]] for x in seen if x[0] == "V")
    gone = [x for x in seen if x[0] == "L"]
    if gone:
        bad.append(f"{len(gone)} pages were given up by the lanes, first {gone[0]}")
    ends = [int(x[3]) for x in seen if x[0] == "D"]
    w = max([x for x, _, win_ in ways(work) if win_], default=0)
    if notes is not None:
        notes |= dict(ways=[x for x, _, win_ in ways(work) if win_], behind=behind(work, wins))
    return bad, f"{row * 2} pages written until {ends[3] if len(ends) > 3 else '-'}, {v[2]} words of weights out of them until {v[4]}" + (f", longest way of a page {w} cycles" if w else "")


def rewrite(params, defines, seeds):
    """Worn blocks are written again with what stands in them, from the flash to HBM and back, while the weights are read out of the same blocks all the time (KEEP): not one
    word of the stream may be wrong or lost, and at the end the blocks read as before. In windows, or beside the stream at any moment. The tiles work, so in a window the ring is
    read as fast as the port of HBM can: the words for the last pages must come in time all the same."""
    sim, total = run.build(params, defines), 0
    for s in seeds:
        for win in (1, 0):
            bad, info = rewrite_one(sim, s, win, params)
            print(f"blocks written again with their contents, {'in windows' if win else 'at any moment'}, seed {s}: {'ok' if not bad else 'WRONG'}  {info}", *bad[:6], sep="\n    " if bad else " ", flush=True)
            total += bool(bad)
    return total


REAL = dict(tprog=75_000, terase=1500, tr=2000)             # times of the real flash; only the erase is short, it has a reserve of its own (cfg_t_erase)


def quiet_one(sim, s, params, flash, long, pages, fair, lots):
    """Pages written in windows as the controller opens them: all weights of the step have come. The tiles read them in the ring as fast as the port of HBM lets them, and a copy from flash to HBM
    goes on beside with a small share -> what is wrong, ways of the pages, cycles that their programs end behind the window, number of pages that were on
    their way while the tiles read (at least: counted with the words of the tiles at the full rate of the port)."""
    pl, bl, ring = params.get("PL_LG", 5), params.get("BLK_LG", 3), 1 << params.get("HA_W", 13)
    row, r, mem = 1 << pl + bl, rng(8500 + s), ref.Memories(pl, bl)
    p = traffic.Plan(r, mem, ring)
    share, parts = int(r.choice([4, 8, 16])), []
    while len(parts) < 6:
        parts += traffic.stream(r, 4 * int(r.integers(1000)), 2, late=0.0)
    p.add(1, 300 * row, ring + 65536, pages, win=1, gap=0)
    p.add(0, 500 * row + int(r.integers(100)), ring + 200_000, pages, gap=0)
    words = 64 * sum(traffic.SHAPE["pages"][k] for k, _, _ in parts)            # groups of four pages, 64 words each
    work = folder(f"reserve_quiet_{s}")
    ref.write_test(work, p.cmds, parts, [(-words, long, long)] * 40)
    code, text = run.simulate(sim, work, seed=s, lo=ring, hi=1 << 21, share=share, rows=1, lots=lots, hfair=fair, t_prog=-(-(flash["tprog"] + flash["tr"] + WAY) // 64), limit=400_000, **flash,
                              **{k + str(i): v[i] for k, v in traffic.SHAPE.items() for i in range(2)})
    if code or "rror" in text:
        return [f"ended with {code}: " + " | ".join(text.splitlines()[-6:])], [], [], 0
    seen = [ln.split() for ln in (work / "seen.out").read_text().splitlines()]
    wins = [(int(x[1]), int(x[2]), int(x[2])) for x in seen if x[0] == "W"]
    bad = ref.judge(work, mem, p.cmds, wins, ring, lo=ring, hi=1 << 21)
    read = next(int(x[1]) for x in seen if x[0] == "K") * 256 // 205
    under = sum(int(ln.split()[2]) < read for ln in (work / "flash.out").read_text().splitlines() if ln[0] == "P")
    last = next(int(x[5]) for x in seen if x[0] == "V")
    if not wins or last > wins[0][0]:
        bad.append(f"the window was open from {wins[:1]} on, but weights came until {last}")
    return bad, [x for x, _, w in ways(work) if w], behind(work, wins), under


def reserve(params, defines, seeds):
    """Does the reserve that the controller sets hold? A page starts if its window stays open for the program, one read of the flash and 4,000 cycles for the way of the page: T_PROG = 1,266 units
    of 64 cycles with the real flash. The port of HBM takes a read after FAIR cycles at the latest (0: never while writes wait). KIND=quiet,stream:
      quiet   the window opens when the weights of the step have come, as in the product: no page may end behind it
      stream  the runs of `rewrite`: the weights go on in the window. A plane then has more than one read to do before it can program, so this only tells how late the pages are
    FLASH=fast,real: program and read 600 and 200 cycles, or 75,000 and 2,000. Words that are wrong are never allowed."""
    sim, total = run.build(params, defines), 0
    for kind in os.environ.get("KIND", "quiet,stream").split(","):
        for which in os.environ.get("FLASH", "fast,real").split(","):
            flash = FAST if which == "fast" else REAL
            t_prog = -(-(flash["tprog"] + flash["tr"] + WAY) // 64)
            for fair in [int(x) for x in os.environ.get("FAIR", "1,128,256,400,0").split(",")]:
                all_, late, wrong, rest = [], [], 0, []
                for s in seeds:
                    if kind == "quiet":
                        bad, w, b, more = quiet_one(sim, s, params, flash, *((12_000, 160) if which == "fast" else (100_000, 96)), fair, 12 if which == "fast" else 50)
                        rest.append(more)
                    else:
                        notes = {}
                        bad, _ = rewrite_one(sim, s, 1, params, name=f"reserve_{which}_{fair}_{s}", flash=flash, lengths=(6000, 12_000, 30_000) if which == "fast" else (81_100, 84_000, 160_000), notes=notes,
                                             hfair=fair, t_prog=t_prog, lots=4 if which == "fast" else 12, limit=3_000_000)
                        w, b = notes.get("ways", []), notes.get("behind", [])
                        bad = [x for x in bad if "outside of every window" not in x] + ([] if w else ["no page was written"])
                    all_ += w
                    late += [x for x in b if x]
                    wrong += bool(bad)
                    for x in bad[:4]:
                        print(f"    {kind}, {which} flash, fair {fair}, seed {s}: {x}", flush=True)
                all_.sort(reverse=True)
                print(f"{kind}, {which} flash, T_PROG = {t_prog} units, HBM takes a read after {f'{fair} cycles' if fair else 'all writes'}, seeds {seeds[0]} to {seeds[-1]}: {'ok' if not wrong else 'WRONG'}  {len(all_)} pages, "
                      f"way at most {all_[0] if all_ else '-'} of {WAY} + {flash['tr']} cycles (99 % below {all_[len(all_) // 100] if all_ else '-'}), {len(late)} end behind their window, up to {max(late, default=0)} cycles"
                      + (f"; at least {sum(rest)} of the pages came while the tiles read" if rest else ""), flush=True)
                total += wrong
    return total


def ways_base(work, pl, shift):
    """The same with the real base die -> [(cycles, page, win, senses that began on the way)]. Its blocks have other numbers inside, so the plane tells which program it was: a plane has one page
    under way at a time. Page 0 counts until its erase begins. shift: the clock of the core dies against the one of the strip."""
    log = [ln.split() for ln in (work / "nand.log").read_text().splitlines()]
    sense = np.array(sorted(int(x[1]) + shift for x in log if x[0] == "S"))
    start, out = {}, []
    for x in log:
        if x[0] in "PE":
            start.setdefault(int(x[2]) % (1 << pl), []).append(int(x[1]) + shift)
    for ln in (work / "seen.out").read_text().splitlines():
        if ln[0] == "B":
            pg, t, win = map(int, ln.split()[1:])
            t0 = min((x for x in start.get(pg % (1 << pl), []) if x > t), default=None)
            if t0 is not None:
                out.append((t0 - t, pg, win, int(np.searchsorted(sense, t0) - np.searchsorted(sense, t))))
    return sorted(out, reverse=True)


def startup(params, defines, seeds):
    """Exercise the actual reset tree of the same binary as join, without waiting for flash boot."""
    sim = run.build(params, [*defines, "REAL_BASE"])
    wrong = 0
    for seed in seeds:
        work = folder(f"startup_{seed}")
        code, text = run.simulate(sim, work, seed=seed, check_channel_reset=1)
        if code or "PASS channel reset" not in text or "%Error" in text:
            wrong += 1
            print(f"startup seed {seed} failed: {text[-500:]}")
    print(f"Channel reset passed {len(seeds) - wrong}/{len(seeds)} randomized starts")
    return wrong


def join(params, defines, seeds):
    """The strip and its DMA with the real channel of the base die (rtl/hbf/hbf_channel.sv) and the model of its core dies: a small model goes from HBM into
    the flash and is read back, as weights and by copies; then blocks are written again in windows while others are read. SMALL=1: half the model, half the parts, half as much to write again.
    TR=500: cycles of a sense of the flash."""
    sim = run.build(params, [*defines, "REAL_BASE"])
    pl, bl = params.get("PL_LG", 5), params.get("BLK_LG", 4)
    planes, row, ring, total = 1 << pl, 1 << pl + bl, 1 << params.get("HA_W", 13), 0
    small = bool(os.environ.get("SMALL"))
    m, per = row >> small, 4 >> small                        # pages of the model; pages for every plane that are written later
    for s in seeds:
        r = rng(4000 + s)
        tprog, terase, tr = 1500, 4000, int(os.environ.get("TR", 500))
        mem = ref.Memories(pl, bl, 8 * row, blank=True)
        p = traffic.Plan(r, mem, ring)
        hi, back = (1 << 20) + 4096, ring + 2 * 16 * row        # words of HBM: the model and a second row; what is read back
        wins, t = [(100, 250_000, 250_000)], 250_500
        for _ in range(200):
            long = int(r.choice([3000, 12_000, 30_000, 60_000]))
            wins.append((t, t + long, t + long if r.integers(4) else t + int(r.integers(1, long))))
            t += long + int(r.integers(200, 6000))
        p.add(1, 0, ring, m, win=s % 2, gap=0)                                                # a row of blocks as one run: the small model
        p.add(0, int(r.integers(1, m // 2)), back, m // 4 + 5, gap=0)                       # a run that begins and ends anywhere
        its = [(int(pg), back + 16 * (row // 4 + 10 + i), 0, 0) for i, pg in enumerate(r.choice(m, 40, replace=False))]
        g = int(r.integers(m // 4 - 8)) * 4
        p.add(0, items=its + [(g, back + 16 * (row // 4 + 60), 7, 1)], gap=0)                   # single pages, and groups as experts lie in HBM
        p.add(1, items=[(row + i * planes + int(q), ring + 16 * (row + i * planes + int(q)), 0, 0) for i in range(per) for q in r.permutation(planes)], win=1, gap=0)    # some pages for every plane through a list
        retry = 100 * (s % 2)
        if retry:                                                                               # with moved read levels not while the weights are read there: known fault NEW-RD-1 of the base die
            p.add(1, row + per * planes, ring + 16 * (row + per * planes), per * planes, win=1, gap=0)
        else:                                                                                   # the first pages of the model again with the same contents, while the weights are read out of these blocks
            p.add(1, 0, ring, per * planes, win=1, gap=0)
        p.add(0, 0, back + 16 * row, m, gap=0)                                                # new pages, and old ones that KEEP still shows
        p.add(0, row, back + 32 * row, per * planes, gap=0)
        parts = [(i & 1, [0, 23, 35, 58, 70, 93][i % (2 if small else 6)], int(r.integers(2))) for i in range(60 >> small)]       # the first row as parts of experts, again and again
        mem.words = dict(p.hbm)
        work = folder(f"join_{s}")
        ref.write_test(work, p.cmds, parts, wins, hbm=p.hbm)
        code, text = run.simulate(sim, work, seed=s, lo=ring, hi=hi, tr=tr, tprog=tprog, terase=terase, share=255, img=1, img_page=0, img_word=ring, parts_after=1, rows=4, limit=150_000,
                                  nandlog=work / "nand.log", retry=retry, hlat=100, erases=16, **{k + str(i): v[i] for k, v in traffic.SHAPE.items() for i in range(2)})
        if code or "Error" in text:
            bad = [f"the simulation ended with {code}: " + " | ".join(text.splitlines()[-6:])]
        else:
            bad = ref.judge(work, mem, p.cmds, wins, ring, lo=ring, hi=hi)
            seen = [ln.split() for ln in (work / "seen.out").read_text().splitlines()]
            now, clock = next((int(x[1]), int(x[2])) for x in seen if x[0] == "T")
            first = next(int(x[3]) for x in seen if x[0] == "D" and x[1] == "0")                # from then on every command that writes wants a window
            last, log = 8 + 2, [ln.split() for ln in (work / "nand.log").read_text().splitlines()]      # the block behind the spare ones holds the tables of the channel
            work_ = [(x[0], int(x[1]) - clock + now, int(x[2])) for x in log if x[0] in "PE" and int(x[2]) >> pl + bl < last]
            late = [(k, t0, pg) for k, t0, pg in work_ if t0 > first and not any(a <= t0 and t0 + (tprog if k == "P" else terase) <= z for a, _, z in [(a, b, max(b, z)) for a, b, z in wins])]
            if late:
                bad.append(f"{len(late)} programs or erases outside of the windows, first {late[:3]}")
            v = [int(x) for x in next(x for x in seen if x[0] == "V")[1:]]
            print(f"  programs {sum(k == 'P' for k, *_ in work_)}, erases {sum(k == 'E' for k, *_ in work_)}, tables {len([x for x in log if x[0] in 'PE']) - len(work_)}, senses {sum(x[0] == 'S' for x in log)}, "
                  f"words of weights {v[2]}, cycles {now}, answers {[int(x[3]) for x in seen if x[0] == 'D']}", flush=True)
            for text, some in (("no sense begins meanwhile", [w for w, _, _, n in ways_base(work, pl, now - clock) if n == 0]), ("weights or copies are read meanwhile", [w for w, _, _, n in ways_base(work, pl, now - clock) if n])):
                print(f"  from the start of a page in the DMA to its program or erase in the core die, {text}: {len(some)} pages" + (f", longest {some[0]}, middle {some[len(some) // 2]} cycles" if some else ""), flush=True)
        print(f"join seed {s}: {'ok' if not bad else 'WRONG'}", flush=True)
        for b in bad[:10]:
            print("    " + b, flush=True)
        total += bool(bad)
    return total


def weights_only(sim, name, seed, parts, hard, notes=None, **plus):
    """Parts of experts without any command. -> (what is wrong, words of 256 bytes, cycles from the first to the last). notes: a list that gets what LOCK has counted"""
    r = rng(77, seed)
    work = folder(f"{name}_{seed}")
    ref.write_test(work, [], traffic.stream(r, 4096, parts, late=0.6))
    s = dict(seed=seed + 1, rows=4 * (seed & 2) // 2, **{k + str(i): v[i] for k, v in traffic.SHAPE.items() for i in range(2)})
    if hard:
        s |= dict(stall=int(r.choice([0, 100, 600])), retry=int(r.choice([0, 200])), cecc=100, shuffle=int(r.integers(2)), hstop=int(r.choice([0, 3, 10])), wstop=int(r.choice([0, 3])), rate=int(r.choice([64, 192, 256])))
    code, text = run.simulate(sim, work, **(s | plus))
    if code or "rror" in text:
        return [f"ended with {code}: " + " | ".join(text.splitlines()[-6:])], 0, 1
    v = [int(x) for x in next(ln for ln in (work / "seen.out").read_text().splitlines() if ln[0] == "V").split()[1:]]
    bad = [f"rules {v[0]:b}, wrong words {v[1]}, pages missing {v[5]}"] if v[0] or v[1] or v[5] else []
    same = [ln for ln in text.splitlines() if ln.startswith("LOCK")]
    if notes is not None:
        notes += same
    return bad + ([] if same or name != "lock" else ["nothing was compared"]), v[2], v[4] - v[3] + 1


def lock(params, defines, seeds):
    """The strip with a DMA that gets no command beside the strip of before: not one cycle of difference."""
    sim = run.build(params, [*defines, "LOCK"])
    total = 0
    for s in seeds:
        for hard in (0, 1):
            notes = []
            bad, words, span = weights_only(sim, "lock", 2 * s + hard, 24, hard, notes)
            print(f"lock seed {s} hard {hard}: {'ok' if not bad else 'WRONG'}, {words} words in {span} cycles = {words * 256 / span:.1f} GB/s. {' '.join(notes)}", *bad, sep="\n    " if bad else " ", flush=True)
            total += bool(bad)
    return total


# ------------------------------------------------------------ rates, with the flash of the product: 128 planes, 2 us, 75 us, 192 GB/s; HBM port 205 GB/s, 150 cycles
SPEED = dict(tr=2000, tprog=75_000, terase=3_000_000, lat=100, rate=192, hrate=205, hlat=150, half=1, nodump=1, keep=1, limit=400_000)
PLANES = 128


def measure(sim, name, cmds=(), parts=(), windows=(), hbm=None, **plus):
    """One run -> what the bench has seen: words of weights and their time, commands, programs."""
    work = folder(name)
    ref.write_test(work, list(cmds), parts, windows, hbm=hbm)
    s = dict(seed=1, **SPEED, **{k + str(i): v[i] for k, v in traffic.SHAPE.items() for i in range(2)}) | plus
    code, text = run.simulate(sim, work, **s)
    if code or "%Error" in text:
        raise SystemExit(f"{name} ended with {code}: " + " | ".join(text.splitlines()[-6:]))
    seen = [ln.split() for ln in (work / "seen.out").read_text().splitlines()]
    v = [int(x) for x in next(s for s in seen if s[0] == "V")[1:]]
    given, ends = {int(s[1]): int(s[2]) for s in seen if s[0] == "S"}, {int(s[1]): (int(s[2]), int(s[3])) for s in seen if s[0] == "D"}
    prog = [[int(x) for x in ln.split()[1:]] for ln in (work / "flash.out").read_text().splitlines() if ln[0] == "P"]
    if v[0] or v[1] or v[5] or any(e for e, _ in ends.values()) or len(ends) != len(cmds) or any(s[0] in "XE" for s in seen):
        raise SystemExit(f"{name}: rules {v[0]:b}, wrong words {v[1]}, pages missing {v[5]}, answers {ends}, {[s for s in seen if s[0] in 'XE'][:4]}")
    return dict(words=v[2], first=v[3], last=v[4], given=given, ends=ends, prog=prog, opens=[(int(s[1]), int(s[2])) for s in seen if s[0] == "W"])


def weights(pages, kind="dropped"):
    """Parts of experts one behind the other from page 0 of the channel on. dropped: nobody wants them, so only the way to the staging counts; stored: they go to the ring in HBM."""
    out, at, i = [], 0, 0
    while at < pages // 4:
        out.append((i & 1, at, int(kind == "dropped")))
        at += traffic.SHAPE["pages"][i & 1]
        i += 1
    return out


def gbs(words, cycles):
    return words * 256 / cycles


def rates(params, defines, seeds):
    """The numbers of the design page. -> $RATES, a list of {what, value, unit, needed, command, log}"""
    import json
    sim = run.build(params, defines)
    what = os.environ.get("ONLY", "read write beside window moment").split()
    nums = lambda name, some: [float(x) if "." in x else int(x) for x in os.environ.get(name, some).split(",")]         # UNITS, SHARES, W, ROUNDS, PAGES, ROWS_W: parts of it, or shorter
    out, cmd = [], "python tb/soc/dma/run.py rates " + " ".join([f"{k}={v}" for k, v in params.items()] + [f"-D{d}" for d in defines])
    ring = 1 << params.get("HA_W", 13)

    def say(text, value, unit, needed="", **more):
        out.append(dict(what=text, value=round(value, 3), unit=unit, needed=needed, command=cmd, **more))
        print(f"{text}: {value:.3f} {unit}" + (f"   (needed: {needed})" if needed else "") + (f"   {more}" if more else ""), flush=True)
    far = 1 << 20                                           # first page of the flash that the weights do not use
    if "read" in what:                                      # flash -> HBM alone, a run of 32 MiB; from the first order to the answer, and without the first sense
        for win, share in ((1, 1), (0, 255)):
            n = 8192
            m = measure(sim, f"read_{win}", [ref.Command(0, far, ring, n, win=win, at=200)], windows=[(100, 10**8, 10**8)], share=share)
            t0, t1 = m["given"][0], m["ends"][0][1]
            say(f"flash -> HBM alone, one run of {n} pages, win {win}, share {share}", n * 4096 / (t1 - t0), "GB/s", ">= 180", without_first_page=round(n * 4096 / (t1 - t0 - 2100), 1))
        its = [x for i in range(64) for x in ((far + 300 * i, ring + 2240 * i, 22, 1), (far + 300 * i + 140, ring + 2240 * i + 1472, 11, 1))]
        c = ref.Command(0, 0, 1 << 21, len(its), win=1, items=its, at=200)
        m = measure(sim, "read_experts", [c], windows=[(100, 10**8, 10**8)], hbm=ref.list_words(1 << 21, its, len(its)))
        say("flash -> HBM alone, list of 64 experts (parts of 23 and 12 groups, as they lie in this channel)", 64 * 35 * 4 * 4096 / (m["ends"][0][1] - m["given"][0]), "GB/s", ">= 180")
        its = [(far + 16 * i, ring + 64 * i, 0, 1) for i in range(1024)]
        c = ref.Command(0, 0, 1 << 21, len(its), win=1, items=its, at=200)
        m = measure(sim, "read_groups", [c], windows=[(100, 10**8, 10**8)], hbm=ref.list_words(1 << 21, its, len(its)))
        say("flash -> HBM alone, list of 1,024 scattered single groups of four pages", 4096 * 4096 / (m["ends"][0][1] - m["given"][0]), "GB/s")
        its = [(far + 13 * i, ring + 16 * i, 0, 0) for i in range(1024)]
        c = ref.Command(0, 0, 1 << 21, len(its), win=1, items=its, at=200)
        m = measure(sim, "read_single", [c], windows=[(100, 10**8, 10**8)], hbm=ref.list_words(1 << 21, its, len(its)))
        say("flash -> HBM alone, list of 1,024 scattered single pages", 1024 * 4096 / (m["ends"][0][1] - m["given"][0]), "GB/s")
        for share in (1, 4, 16, 64):
            n = 64 * share if share < 16 else 1024 * share // 16
            m = measure(sim, f"read_share{share}", [ref.Command(0, far, ring, n, at=200)], share=share)
            say(f"flash -> HBM alone, share {share}", n * 4096 / (m["ends"][0][1] - m["given"][0]), "GB/s", f"about {share}")
    if "write" in what:                                     # HBM -> flash alone, pages that need no erase: some rows of all planes
        full, rows = PLANES * 4096 / 75_000, nums("ROWS_W", "5")[0]
        for units in nums("UNITS", "64,128"):
            n = PLANES * rows
            m = measure(sim, f"write_{units}", [ref.Command(1, far + PLANES, ring, n, win=1, at=200)], windows=[(100, 10**8, 10**8)], units=units, open=units)
            t0, t1 = m["given"][0], m["ends"][0][1]
            starts = {}                                     # of the programs by plane: from page to page the plane takes a program and the way of the next page
            for pg, a, *_ in m["prog"]:
                starts.setdefault(pg % PLANES, []).append(a)
            turn = float(np.mean([(max(v) - min(v)) / (len(v) - 1) for v in starts.values()]))
            say(f"HBM -> flash alone, {n} pages, {units} pages at a time in the base die", n * 4096 / (t1 - t0), "GB/s", f">= {0.9 * full:.2f} (90 % of {full:.2f})" if units == 128 else "",
                of_all_planes=round(n * 4096 / (t1 - t0) / full, 3), without_begin_and_end=round(PLANES * 4096 / turn, 2), cycles_from_page_to_page=round(turn))
    if "beside" in what:                                    # weights beside copies of 1 GB/s: 200 us of the stream
        for kind in ("dropped", "stored"):
            pages = 9600
            base = measure(sim, f"free_{kind}", [], weights(pages, kind))
            g0 = gbs(base["words"], base["last"] - base["first"])
            say(f"weights alone, {kind}", g0, "GB/s", words=base["words"], cycles=base["last"] - base["first"])
            for share in nums("SHARES", "1,2,4"):
                m = measure(sim, f"beside_{kind}_{share}", [ref.Command(0, far + 4096 * i, ring + (i << 16), 48 * share, tag=i, at=200 + 2 * i) for i in range(4)], weights(pages, kind), share=share)
                g = gbs(m["words"], m["last"] - m["first"])
                part = [n for n, (e, t) in m["ends"].items() if t < m["last"]]
                say(f"weights beside copies flash -> HBM with share {share}, {kind}", g / g0 * 100, "% of the rate alone", ">= 99" if share == 1 else "", gbs=round(g, 2),
                    copies_gbs=round(sum(48 * share for _ in part) * 4096 / max(1, max([m["ends"][n][1] for n in part], default=1) - 200), 2))
    if "window" in what:                                    # blocks written again in windows: 128 pages, one per plane, whenever 128 / w pages of weights have come
        for units in nums("UNITS", "64,128"):
            for w in nums("W", "1,2,4"):
                step = int(PLANES / w * 100)                # pages of weights between two windows
                k = nums("ROUNDS", "1" if w < 2 else "2")[0]
                long = 75_000 + 2_000 + 3_500 + 45_000 * PLANES // 128 + (80_000 if units < PLANES else 0)
                cmds = [ref.Command(1, far + PLANES * (i + 1), ring + 4096 * i, PLANES, tag=i, win=1, at=-(step * (i + 0.5)) * 16) for i in range(k)]
                for c in cmds:
                    c.at = int(c.at)
                wins = [(int(-(step * (i + 0.5)) * 16), long, long) for i in range(k)]
                m = measure(sim, f"window_{units}_{w}", cmds, weights(step * k), wins, units=units, open=units)
                busy = [(a, max(p[2] for p in m["prog"] if a <= p[1] < b)) for a, b in m["opens"]]
                say(f"weights while {w:g} % as many pages are written again, in windows, {units} pages at a time", gbs(m["words"], m["last"] - m["first"]), "GB/s", words=m["words"], cycles=m["last"] - m["first"],
                    pages=len(m["prog"]), window_cycles=[b - a for a, b in busy])
    if "moment" in what:                                    # the same pages one by one at any moment
        r = rng(5)
        for w in nums("W", "0.2,1,2,4"):
            n = nums("PAGES", "12" if w < 0.5 else "24")[0]
            total = int(n / w * 100)
            at = np.sort(r.integers(1, total - 1000, n))
            cmds = [ref.Command(1, far + (2 + 2 * i << 7) + int(r.integers(PLANES)), ring + 16 * i, 1, tag=i, at=-int(a) * 16) for i, a in enumerate(at)]
            m = measure(sim, f"moment_{w}", cmds, weights(total), share=255)
            say(f"weights while {w:g} % as many pages are written again, one by one at any moment", gbs(m["words"], m["last"] - m["first"]), "GB/s", words=m["words"], cycles=m["last"] - m["first"], pages=len(m["prog"]))
    if os.environ.get("RATES"):
        f = Path(os.environ["RATES"])
        old_ = [x for x in (json.loads(f.read_text()) if f.exists() else []) if (x["what"], x["command"]) not in {(y["what"], y["command"]) for y in out}]
        f.write_text("[\n" + ",\n".join(" " + json.dumps(x) for x in old_ + out) + "\n]\n")
    return 0
