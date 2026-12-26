"""Step tables for the test of the firmware, and the packets that have to come out of them.

Two shapes, sizes of a record count from studies/soc_arch (`final.json`, "base"): MiniMax M4 26 records per layer in one wave, 1,876 per step; DeepSeek-V4.1-Flash 116 per layer in four waves, 4,720 per step.
A table here has a few layers of that shape. An entry has 128 bytes: a record of 64 bytes, then w16 queue and last, w17 the mask of the targets, w18 to w21 four patches (soc.md section 8).
expect() says what the packet of an entry is in step s: written from the text, whole 1,024-bit integers, no loops over words as a program would do it."""
import random

from packets import ENGINES, Pkt, R, TILES, VECS, to

FULL = (1 << 1024) - 1
ENT = {n: (b, w) for n, b, w, _ in R.ENTRY}
REC = {k: {n: (b, w) for n, b, w, _ in f} for k, f in R.REC.items()}
ALL_TILES, ALL_VECS, ALL_ENG = to(*TILES), to(*VECS), to(*ENGINES)


def entry(kind, targets, queue=0, last=0, patches=(), **fields):
    """fields: of the record; patches: (name of a field or (word, bit), factor)."""
    x = R.pack(kind, **fields)
    put = lambda n, v: v << ENT[n][0]
    assert len(patches) <= 4
    x |= put("queue", queue) | put("last", last) | put("xm", targets[0]) | put("ym", targets[1])
    for i, (where, mul) in enumerate(patches):
        word, bit = where if isinstance(where, tuple) else divmod(REC[kind][where][0], 32)
        assert bit <= 16, (kind, where, "a patch may not leave its word")
        x |= put(f"p{i}_word", word) | put(f"p{i}_bit", bit) | put(f"p{i}_mul", mul & 0xFFFF)
    return x


def expect(e, step):
    """The packet that the controller has to send for this entry in this step."""
    g = lambda n: e >> ENT[n][0] & (1 << ENT[n][1]) - 1
    rec = e & (1 << 512) - 1
    for i in range(4):
        b = 32 * g(f"p{i}_word") + g(f"p{i}_bit")
        f = rec >> b & 0xFFFF
        rec = rec & ~(0xFFFF << b) | (f + step * g(f"p{i}_mul")) % 65536 << b
    return Pkt("REC", g("xm"), g("ym"), g("queue"), 0, rec)


def m4(layers=3, seed=1, tag0=0):
    """Layer of MiniMax M4: scan of the index, attention over chosen blocks, W_Q (example of soc.md section 7), W_KV, W_O, router, vector programs, one layer of experts on both stacks."""
    r, out, tag, cnt = random.Random(seed), [], tag0, 1
    adds = 7                                                              # what every counter grows in a step
    def rec(kind, targets, queue=0, **f):
        nonlocal tag, cnt
        w, a = cnt, cnt % 60 + 1
        cnt = a
        pat = [("wait_val", adds)] + ([("wait2_val", 2 * adds)] if kind.startswith("vec") else []) + ([("step", 1)] if kind == "eng_layer" else [])
        t = ALL_VECS if kind in ("tile_mat", "tile_att", "tile_scan") else ALL_TILES
        out.append(entry(kind, targets, queue, 0, pat, tag=tag & 255, wait_cnt=w, wait_val=r.randrange(65536), add_cnt=a, add_val=1, add_xm=t[0], add_ym=t[1], **f))
        tag += 1
    for l in range(layers):
        base = 0x40000 * (l + 1)
        for u in range(3): rec("vec_run", ALL_VECS, op=0, unit=u, prog=0x4000 + 0x200 * u, args=r.getrandbits(256))
        rec("tile_mat", ALL_TILES, op=0, bank=0, gx=1, gy=1, sfirst=0, slast=7, base=base << 6, beats1=111, bstep=3584, wconv=0, outs=2048, rexp=60, xbase=r.getrandbits(31) & ~63, xstep=112, tstep=1024, lstep=64, dest=r.getrandbits(31) & ~63)
        rec("tile_mat", ALL_TILES, op=0, bank=1, gx=1, gy=0, slast=7, base=base + 4096 << 6, beats1=111, bstep=1792, outs=512, rexp=2, xbase=r.getrandbits(31) & ~63, xstep=112, tstep=256, lstep=16, dest=r.getrandbits(31) & ~63)
        for u in range(3): rec("vec_norm", ALL_VECS, op=1, unit=u, cmd=r.getrandbits(80), src=u * 128, dst8=u * 64, dst4=512 + u * 64)
        for p in range(4):
            rec("tile_scan", ALL_TILES, op=2, bank=p & 1, first=1, q1=7, p1=3, hg1=15, koff=0x1000 + l, kevery=2, kconv=1, beats1=1, k1=255, nfirst=8 * p, win=16, qbase=r.getrandbits(31), qstep=16, sstep=64, signs=r.getrandbits(31), unit=2, tstep=512, lstep=64,
                dest=r.getrandbits(31))
        rec("tile_scan", ALL_TILES, op=2, bank=0, merge=1, q1=7, p1=3, k1=255, nfirst=0, qbase=r.getrandbits(31), qstep=512, sstep=64, tstep=64, dest=r.getrandbits(31))
        for p in range(5):
            rec("tile_att", ALL_TILES, op=1, bank=p & 1, chains=0, srca=1, chosen=1, causal=1, pool=int(l > 1), q1=7, hg1=127, koff=0x2000, beats1=3, kesize=4, voff=1, outs=192, nfirst=32 * p, c=0x3C00, k=6, rexp=61, qbase=r.getrandbits(31), qstep=128,
                listep=32, list=r.getrandbits(31), top=256, unit=4, kstep=8, tstep=384, lstep=3, dest=r.getrandbits(31))
        rec("vec_run", ALL_VECS, op=0, unit=0, prog=0x4800, args=r.getrandbits(256))
        rec("tile_mat", ALL_TILES, op=0, bank=0, gx=1, gy=1, slast=7, base=base + 8192 << 6, beats1=191, bstep=6144, outs=448, rexp=1, xbase=r.getrandbits(31) & ~63, xstep=192, tstep=112, lstep=14, dest=r.getrandbits(31) & ~63) if False else \
            rec("tile_mat", ALL_TILES, op=0, bank=0, gx=1, gy=1, slast=7, base=base + 8192 << 6, beats1=95, bstep=6144, outs=448, rexp=1, xbase=r.getrandbits(31) & ~63, xstep=192, tstep=112, lstep=14, dest=r.getrandbits(31) & ~63)
        rec("tile_mat", ALL_TILES, op=0, bank=1, gx=0, gy=1, slast=15, own=1, base=base + 12288 << 6, beats1=55, bstep=448, outs=128, xbase=r.getrandbits(31) & ~63, xstep=56, tstep=8, lstep=2, dest=r.getrandbits(31) & ~63)
        rec("vec_move", ALL_VECS, op=2, unit=0, dir=2, where=2, addr=0, words1=27, lines1=127, stride=64, ram=0, rstep=8)
        rec("vec_move", ALL_VECS, op=2, unit=1, dir=3, where=2, addr=0, words1=0, lines1=15, ram=1024, rstep=1)
        rec("eng_layer", ALL_ENG, 0, op=0, set=0, page=0x1000 * l + r.randrange(4096), res=r.getrandbits(24), layer=l, step=0, sbase=r.getrandbits(31), sstep=448, kstep=112, abase=0, lasts=16, climg=0, climu=0)
        rec("vec_run", ALL_VECS, op=0, unit=2, prog=0x5000, args=r.getrandbits(256))
        if l % 2 == 0: rec("eng_copy", (1, 1 << 4), 1, op=1, set=0, write=0, list=1, page=0, lane=0, channel=l & 15, word=r.getrandbits(25), count=48, items=r.getrandbits(31))
        else: rec("vec_run", ALL_VECS, op=0, unit=1, prog=0x5200, args=r.getrandbits(256))
    return finish(out)


def v41(layers=2, seed=2, waves=4):
    """Layer of DeepSeek-V4.1-Flash: other widths, 6 choices found by the program of the vector tile, scale per 32, state-free attention over windows and whole lists, four waves with counters of their own, 29 records each."""
    r, out, tag = random.Random(seed), [], 0
    adds = 11
    def rec(w, kind, targets, queue=0, more=(), **f):
        nonlocal tag
        pat = [("wait_val", adds + w)] + ([("wait2_val", 3)] if kind.startswith("vec") else []) + list(more)
        t = ALL_VECS if kind.startswith("tile") else ALL_TILES
        out.append(entry(kind, targets, queue, 0, pat, tag=tag & 255, wait_cnt=1 + 15 * w + tag % 15, wait_val=r.randrange(65536), add_cnt=1 + 15 * w + (tag + 1) % 15, add_val=1 + w, add_xm=t[0], add_ym=t[1], **f))
        tag += 1
    for l in range(layers):
        for w in range(waves):
            for k in range(6):
                rec(w, "tile_mat", ALL_TILES, op=0, bank=k & 1, gx=k % 4, gy=k % 3, e4=k & 1, both=1, own=int(k > 3), sfirst=(256 - 4 * w) & 255 if k == 2 else 4 * w, slast=4 * w + 3, base=r.getrandbits(25) << 6, beats1=63, bstep=1024 << (k & 1), wconv=0, outs=64 << (k % 3),
                    rexp=r.getrandbits(6), xshare=0 if k < 4 else 8, xbase=r.getrandbits(31), xstep=64, tstep=256, lstep=32, dest=r.getrandbits(31))
            for k in range(4):
                rec(w, "tile_att", ALL_TILES, op=1, bank=k & 1, chains=1, srca=k & 1, srcb=1, causal=1, shared=k & 1, sink=int(k == 3), q1=3, glg=0, tg1=1, p1=k, hg1=31, koff=0x100 * k, kevery=0, kconv=0, beats1=1, kesize=3, voff=2, lgstep=0, outs=128, nfirst=65536 - 8 if k == 0 else 8 * k,
                    c=0x3F80, k=10, rexp=r.getrandbits(6), qbase=r.getrandbits(31), qstep=64, foff=64 * l, win=512, wring=10, wesize=3, tstep=128, lstep=2, dest=r.getrandbits(31))
            for u in range(3): rec(w, "vec_run", ALL_VECS, op=0, unit=u, prog=0x4000 + 0x100 * u, args=r.getrandbits(256))
            for u in range(2): rec(w, "vec_norm", ALL_VECS, op=1, unit=u, cmd=r.getrandbits(80), long=u & 1, fset=u, ghalf=u & 1, src=r.getrandbits(11), dst8=r.getrandbits(11), dst4=r.getrandbits(11))
            for u in range(6): rec(w, "vec_move", ALL_VECS, op=2, unit=u % 3, dir=u & 1, where=0, conv=2 if u == 4 else 0, addr=r.getrandbits(31), half=u & 1, words1=u, lines1=r.getrandbits(12), stride=r.getrandbits(24), ram=r.getrandbits(11), rstep=u)
            rec(w, "vec_move", ALL_VECS, op=2, unit=0, dir=2, where=2, addr=1024 * w, words1=11, lines1=63, stride=16, ram=0, rstep=4)
            rec(w, "vec_move", ALL_VECS, op=2, unit=1, dir=3, where=2, words1=0, lines1=47, ram=1024, rstep=1)
            for k in range(2):
                rec(w, "tile_state", ALL_TILES, more=(("lstep", 0), ((11, 16), 0x8000)), op=3, bank=k, adiag=1, cor=k, q1=3, hg1=7, beats1=1, outs=128, nfirst=0, rexp=r.getrandbits(6), qbase=r.getrandbits(31), qstep=32, hstep=4, pbase=r.getrandbits(31), sstep=2, foff=r.getrandbits(25), flip=k,
                    tstep=64, lstep=1, dest=r.getrandbits(31))
            for h in range(2):                                            # one record per engine: other results per stack
                rec(w, "eng_layer", (1, 1 << (4 + 4 * h)), 0, (("step", 1),), op=0, set=1, page=r.getrandbits(22), res=r.getrandbits(24), layer=l, step=0, sbase=r.getrandbits(31), sstep=256, kstep=64, abase=4096 * w, lasts=16, climg=0x4120, climu=0x4120)
            rec(w, "vec_run", ALL_VECS, op=0, unit=2, prog=0x6000, args=r.getrandbits(256))
            rec(w, "eng_copy", (1, 1 << (4 + 4 * (w & 1))), 1, op=1, write=w & 1, list=0, page=r.getrandbits(22), lane=w, channel=4 * w, word=r.getrandbits(25), count=8, items=0)
    return finish(out)


def wild(n=60, seed=3):
    """Entries that no real table has: every bit random, patches at every place where they fit, small rectangles of targets, the constants record on its queue. A program that plays every table must play these too."""
    r, out = random.Random(seed), []
    for i in range(n):
        x = r.getrandbits(512)
        q, t = 0, r.choice([ALL_TILES, ALL_VECS, ALL_ENG, (1 << r.randrange(1, 9), 1 << r.choice([1, 2, 3, 4, 8, 9, 10, 11])), (0x1E, 0x18), (0x1FE, 1 << 9), (1 << r.randrange(1, 9), 1 << 6)])
        if t[0] == 1: q = r.randrange(3)
        x |= q << ENT["queue"][0] | t[0] << ENT["xm"][0] | t[1] << ENT["ym"][0]
        for p in range(4):
            x |= r.randrange(16) << ENT[f"p{p}_word"][0] | r.randrange(17) << ENT[f"p{p}_bit"][0] | r.choice([0, 1, r.getrandbits(16), 0x8000, 0xFFFF]) << ENT[f"p{p}_mul"][0]
        out.append(x)
    return finish(out)


def finish(out):
    out[-1] |= 1 << ENT["last"][0]
    return out


def image(entries):
    return b"".join(e.to_bytes(128, "little") for e in entries)


if __name__ == "__main__":
    from collections import Counter
    for name, t in (("M4", m4()), ("V4.1-Flash", v41()), ("wild", wild())):
        k = Counter("tile" if e >> ENT["ym"][0] & 0xF1E and e >> ENT["xm"][0] & 0x1FE else "vector" if e >> ENT["ym"][0] & 64 else "engine" for e in t)
        print(name, len(t), "records", len(image(t)), "bytes", dict(k))
        e = t[5]
        assert expect(e, 0).data == e & (1 << 512) - 1
