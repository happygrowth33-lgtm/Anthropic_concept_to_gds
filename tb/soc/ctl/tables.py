"""Step tables for the test of the firmware, and the packets that have to come out of them.

Two shapes, numbers of records from studies/soc_arch (`final.json`, "base"): MiniMax M4 26 records per layer in one wave; DeepSeek-V4.1-Flash 116 per layer in four waves. A table here has a few layers of that shape.
The records of a table wait for each other as the tool of the models has to make them, so a model of the nodes can run it (nodes.py): records stand in groups, a group starts when every node of the group before it has added to its counter.
An entry has 128 bytes: a record of 64 bytes, then w16 queue and last, w17 the mask of the targets, w18 to w21 four patches (soc.md section 8).
expect() says what the packet of an entry is in step s: written from the text, whole 1,024-bit integers, no loops over words as a program would do it."""
import random

from packets import ENGINES, Pkt, R, TILES, VECS, to

ENT = {n: (b, w) for n, b, w, _ in R.ENTRY}
REC = {k: {n: (b, w) for n, b, w, _ in f} for k, f in R.REC.items()}
ALL_TILES, ALL_VECS, ALL_ENG = to(*TILES), to(*VECS), to(*ENGINES)
END, QUIET, SKIP = 61, 62, 60                                             # counters of the controller and the vector tiles: end of the step; flash has nothing left to read; steps brought forward without work
CTL = 1, 1 << 6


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


def field(e, n):
    return e >> ENT[n][0] & (1 << ENT[n][1]) - 1


def expect(e, step):
    """The packet that the controller has to send for this entry in this step."""
    rec = e & (1 << 512) - 1
    for i in range(4):
        b = 32 * field(e, f"p{i}_word") + field(e, f"p{i}_bit")
        f = rec >> b & 0xFFFF
        rec = rec & ~(0xFFFF << b) | (f + step * field(e, f"p{i}_mul")) % 65536 << b
    return Pkt("REC", field(e, "xm"), field(e, "ym"), field(e, "queue"), 0, rec)


def raw_packet(p):
    """Packet as it stands in the lists of a table: w0 to w15 data, w16 {kind, addr}, w17 {far, ym, xm}, w18 and w19 extra."""
    return p.data.to_bytes(64, "little") + (p.kind << 28 | p.addr).to_bytes(4, "little") + (p.far << 31 | p.ym << 10 | p.xm).to_bytes(4, "little") + p.extra.to_bytes(8, "little") + bytes(48)


class Table:
    """entries and what stands in the head; `end` and `quiet`: (counter of the controller, what it grows by in a step)."""

    def __init__(self, entries, end, quiet=(0, 0), grow=None, **head):
        self.entries, self.end, self.quiet, self.grow, self.head = list(entries), end, quiet, grow or {}, head
        self.entries[-1] |= 1 << ENT["last"][0]
        self.setup, self.skip = [], []

    def image(self, care=0, numbers=0, requests=0):
        """Head of 128 bytes (table_t of sw/ctl/ctl.h), entries, raw packets."""
        h, n = dict(self.head), len(self.entries)
        w = [0x314C4254, n, self.end[1] << 16 | self.end[0], self.quiet[1] << 16 | self.quiet[0], h.pop("window", 0), h.pop("lead", 0), n if self.setup else 0, len(self.setup), n + len(self.setup) if self.skip else 0, len(self.skip),
             h.pop("share", 0), care, h.pop("errors", 0), h.pop("tokens", 0), numbers, requests, h.pop("shape", 0), *h.pop("holders", (0, 0)), h.pop("n_numbers", 0), h.pop("pause", 0), h.pop("may_wait", 0)]
        assert not h, h
        w[6] += bool(self.setup)
        w[8] += bool(self.skip)
        return b"".join(x.to_bytes(4, "little") for x in w).ljust(128, b"\0") + b"".join(e.to_bytes(128, "little") for e in self.entries) + b"".join(map(raw_packet, self.setup + self.skip))


# ------------------------------------------------------------------------------------------------------------ groups of records that wait for each other
class Rec:
    def __init__(self, kind, targets, queue=0, patches=(), goes=None, val=1, **fields):
        self.kind, self.targets, self.queue, self.patches, self.goes, self.val, self.fields = kind, targets, queue, list(patches), goes, val, fields

    @property
    def cls(self): return "eng" if self.kind.startswith("eng") else self.kind.split("_")[0]
    @property
    def nodes(self): return bin(self.targets[0]).count("1") * bin(self.targets[1]).count("1")


MASK = {"tile": ALL_TILES, "vec": ALL_VECS, "eng": ALL_ENG, "tile vec": (ALL_TILES[0], ALL_TILES[1] | ALL_VECS[1])}


def build(waves, **head):
    """waves: chains that run beside each other, each a list of groups, each a list of Rec. A record adds to the counter of the group that follows in its chain, or to `goes` = (counter, masks).
    One record per chain starts it when the step before is over, one record ends the step when all chains have ended. Each chain has counters of its own and uses them again further down:
    a counter goes on growing, the wait value of a group is what it has got until then, the patch is what it gets in a whole step."""
    each = 59 // len(waves)
    grow, plan = {}, []

    def count(cls, c, n): grow[cls, c] = grow.get((cls, c), 0) + n
    def classes(g): return sorted({r.cls for r in g if r.cls != "eng"} or {"eng"})
    def counter(w, k): return 1 + w * each + k % each

    def add(r, w, k):                                                     # -> (counter, masks), and the books
        if r.goes: return r.goes
        if k == len(waves[w]):
            count("vec", 60, r.nodes * r.val)
            return 60, ALL_VECS
        c = classes(waves[w][k])
        for x in c: count(x, counter(w, k), r.nodes * r.val)
        return counter(w, k), MASK[" ".join(c)]
    for w in range(len(waves)):
        r = Rec("vec_run", ALL_VECS, op=0, unit=w % 3, prog=0x4000, args=w)
        plan.append((r, END, 0, add(r, w, 0)))
    for k in range(max(map(len, waves))):
        for w, g in enumerate(waves):
            if k >= len(g): continue
            have = {c: grow[c, counter(w, k)] for c in classes(g[k])}
            for r in g[k]: plan.append((r, counter(w, k), have[r.cls], add(r, w, k + 1)))
    tail = Rec("vec_run", ALL_VECS, op=0, unit=2, prog=0x4080, args=len(plan))
    plan.append((tail, 60, grow["vec", 60], (END, (ALL_VECS[0] | CTL[0], ALL_VECS[1]))))
    count("vec", END, 8)
    out = []
    for i, (r, c, v, (ac, am)) in enumerate(plan):
        out.append(entry(r.kind, r.targets, r.queue, 0, [("wait_val", grow[r.cls, c])] + r.patches, tag=i & 255, wait_cnt=c, wait_val=v & 0xFFFF, add_cnt=ac, add_val=r.val, add_xm=am[0], add_ym=am[1], **r.fields))
    quiet = sum(r.nodes * r.val for r, *_ in plan if r.goes and r.goes[0] == QUIET)
    return Table(out, (END, 8), (QUIET, quiet) if quiet else (0, 0), grow, **head)


def m4(layers=3, seed=1, care=False, **head):
    """Layer of MiniMax M4, 26 records: vector programs, W_Q (example of soc.md section 7), norms, scan of the index and merging, attention over chosen blocks, W_O, router, one layer of experts on both stacks."""
    r, w = random.Random(seed), []
    for l in range(layers):
        base = 0x40000 * (l + 1)
        big = lambda: r.getrandbits(31) & ~63
        w.append([Rec("vec_run", ALL_VECS, op=0, unit=u, prog=0x4000 + 0x200 * u, args=r.getrandbits(256)) for u in range(3)])
        w.append([Rec("tile_mat", ALL_TILES, op=0, bank=0, gx=1, gy=1, sfirst=0, slast=7, base=base << 6, beats1=111, bstep=3584, wconv=0, outs=2048, rexp=60, xbase=big(), xstep=112, tstep=1024, lstep=64, dest=big()),
                  Rec("tile_mat", ALL_TILES, op=0, bank=1, gx=1, gy=0, slast=7, base=base + 4096 << 6, beats1=111, bstep=1792, outs=512, rexp=2, xbase=big(), xstep=112, tstep=256, lstep=16, dest=big())])
        w.append([Rec("vec_norm", ALL_VECS, op=1, unit=u, cmd=r.getrandbits(80), src=u * 128, dst8=u * 64, dst4=512 + u * 64) for u in range(3)])
        w.append([Rec("tile_scan", ALL_TILES, op=2, bank=p & 1, first=1, q1=7, p1=3, hg1=15, koff=0x1000 + l, kevery=2, kconv=1, beats1=1, k1=255, nfirst=8 * p, win=16, qbase=r.getrandbits(31), qstep=16, sstep=64, signs=r.getrandbits(31), unit=2,
                      tstep=512, lstep=64, dest=r.getrandbits(31)) for p in range(4)])
        w.append([Rec("tile_scan", ALL_TILES, op=2, bank=0, merge=1, q1=7, p1=3, k1=255, nfirst=0, qbase=r.getrandbits(31), qstep=512, sstep=64, tstep=64, dest=r.getrandbits(31))])
        w.append([Rec("tile_att", ALL_TILES, op=1, bank=p & 1, chains=0, srca=1, chosen=1, causal=1, pool=int(l > 1), q1=7, hg1=127, koff=0x2000, beats1=3, kesize=4, voff=1, outs=192, nfirst=32 * p, c=0x3C00, k=6, rexp=61, qbase=r.getrandbits(31), qstep=128,
                      listep=32, list=r.getrandbits(31), top=256, unit=4, kstep=8, tstep=384, lstep=3, dest=r.getrandbits(31)) for p in range(5)])
        w.append([Rec("vec_run", ALL_VECS, op=0, unit=0, prog=0x4800, args=r.getrandbits(256))])
        w.append([Rec("tile_mat", ALL_TILES, op=0, bank=0, gx=1, gy=1, slast=7, base=base + 8192 << 6, beats1=95, bstep=6144, outs=448, rexp=1, xbase=big(), xstep=192, tstep=112, lstep=14, dest=big()),
                  Rec("tile_mat", ALL_TILES, op=0, bank=1, gx=0, gy=1, slast=15, own=1, base=base + 12288 << 6, beats1=55, bstep=448, outs=128, xbase=big(), xstep=56, tstep=8, lstep=2, dest=big())])
        w.append([Rec("vec_move", ALL_VECS, op=2, unit=0, dir=2, where=2, addr=0, words1=27, lines1=127, stride=64, ram=0, rstep=8), Rec("vec_move", ALL_VECS, op=2, unit=1, dir=3, where=2, addr=0, words1=0, lines1=15, ram=1024, rstep=1)])
        w.append([Rec("eng_layer", ALL_ENG, 0, [("step", 1)], op=0, set=0, page=0x1000 * l + r.randrange(4096), res=r.getrandbits(24), layer=l, step=0, sbase=r.getrandbits(31), sstep=448, kstep=112, abase=0, lasts=16, climg=0, climu=0)])
        w.append([Rec("vec_run", ALL_VECS, op=0, unit=2, prog=0x5000, args=r.getrandbits(256)), Rec("vec_run", ALL_VECS, op=0, unit=1, prog=0x5200, args=r.getrandbits(256))])
    if care: w[-1].append(Rec("vec_run", ALL_VECS, op=0, unit=0, prog=0x5400, args=0, goes=(QUIET, CTL)))
    return build([w], **head)


def v41(layers=2, seed=2, waves=4, care=False, **head):
    """Layer of DeepSeek-V4.1-Flash, 116 records: other widths, choices found by the program of the vector tile, scale per 32, attention over windows and whole lists, state blocks that are read from one side and written to the other;
    four waves of 29 records with counters of their own, one record per engine, each with other values."""
    r, out = random.Random(seed), []
    for v in range(waves):
        w = []
        for l in range(layers):
            w.append([Rec("tile_mat", ALL_TILES, val=1 + v, op=0, bank=k & 1, gx=k % 4, gy=k % 3, e4=k & 1, both=1, own=int(k > 3), sfirst=(256 - 4 * v) & 255 if k == 2 else 4 * v, slast=4 * v + 3, base=r.getrandbits(25) << 6, beats1=63, bstep=1024 << (k & 1), wconv=0,
                          outs=64 << (k % 3), rexp=r.getrandbits(6), xshare=0 if k < 4 else 8, xbase=r.getrandbits(31), xstep=64, tstep=256, lstep=32, dest=r.getrandbits(31)) for k in range(6)])
            w.append([Rec("tile_att", ALL_TILES, op=1, bank=k & 1, chains=1, srca=k & 1, srcb=1, causal=1, shared=k & 1, sink=int(k == 3), q1=3, glg=0, tg1=1, p1=k, hg1=31, koff=0x100 * k, kevery=0, kconv=0, beats1=1, kesize=3, voff=2, lgstep=0, outs=128,
                          nfirst=65536 - 8 if k == 0 else 8 * k, c=0x3F80, k=10, rexp=r.getrandbits(6), qbase=r.getrandbits(31), qstep=64, foff=64 * l, win=512, wring=10, wesize=3, tstep=128, lstep=2, dest=r.getrandbits(31)) for k in range(4)])
            w.append([Rec("vec_run", ALL_VECS, 0, op=0, unit=u, prog=0x4000 + 0x100 * u, args=r.getrandbits(256)) for u in range(3)]
                     + [Rec("vec_norm", ALL_VECS, op=1, unit=u, cmd=r.getrandbits(80), long=u & 1, fset=u, ghalf=u & 1, src=r.getrandbits(11), dst8=r.getrandbits(11), dst4=r.getrandbits(11)) for u in range(2)])
            w.append([Rec("vec_move", ALL_VECS, op=2, unit=u % 3, dir=u & 1, where=0, conv=2 if u == 4 else 0, addr=r.getrandbits(31), half=u & 1, words1=u, lines1=r.getrandbits(12), stride=r.getrandbits(24), ram=r.getrandbits(11), rstep=u) for u in range(6)]
                     + [Rec("tile_state", ALL_TILES, patches=(("lstep", 0), ((11, 16), 0x8000)), op=3, bank=k, adiag=1, cor=k, q1=3, hg1=7, beats1=1, outs=128, nfirst=0, rexp=r.getrandbits(6), qbase=r.getrandbits(31), qstep=32, hstep=4, pbase=r.getrandbits(31), sstep=2,
                            foff=r.getrandbits(25), flip=k, tstep=64, lstep=1, dest=r.getrandbits(31)) for k in range(2)])
            w.append([Rec("vec_move", ALL_VECS, op=2, unit=0, dir=2, where=2, addr=1024 * v, words1=11, lines1=63, stride=16, ram=0, rstep=4), Rec("vec_move", ALL_VECS, op=2, unit=1, dir=3, where=2, words1=0, lines1=47, ram=1024, rstep=1)])
            w.append([Rec("eng_layer", (1, 1 << (4 + 4 * h)), 0, [("step", 1)], op=0, set=1, page=r.getrandbits(22), res=r.getrandbits(24), layer=l, step=0, sbase=r.getrandbits(31), sstep=256, kstep=64, abase=4096 * v, lasts=16, climg=0x4120, climu=0x4120) for h in range(2)])
            w.append([Rec("vec_run", ALL_VECS, op=0, unit=2, prog=0x6000, args=r.getrandbits(256)), Rec("vec_run", ALL_VECS, op=0, unit=0, prog=0x6100, args=r.getrandbits(256))])
        if care: w[-1].append(Rec("vec_run", ALL_VECS, op=0, unit=1, prog=0x5400, args=0, goes=(QUIET, CTL)))
        out.append(w)
    return build(out, **head)


def copies(layers=2, seed=4, **head):
    """Pages that come from the flash one by one: records for the second queue of the engine adapters beside the layers."""
    r, w = random.Random(seed), []
    for l in range(layers):
        w.append([Rec("vec_run", ALL_VECS, op=0, unit=0, prog=0x7000, args=r.getrandbits(256))])
        w.append([Rec("eng_copy", (1, 1 << (4 + 4 * h)), 1, op=1, set=0, write=h, list=1 - h, page=r.getrandbits(22), lane=h, channel=l & 15, word=r.getrandbits(25), count=48, items=r.getrandbits(31)) for h in range(2)]
                 + [Rec("eng_layer", ALL_ENG, 0, [("step", 1)], op=0, set=0, page=0x1000 * l, res=5, layer=l, step=0, sbase=r.getrandbits(31), sstep=448, kstep=112, abase=0, lasts=16, climg=0, climu=0)])
    w.append([Rec("vec_run", ALL_VECS, op=0, unit=0, prog=0x7100, args=r.getrandbits(256))])
    return build([w], **head)


def wild(n=60, seed=3):
    """Entries that no real table has: every bit random, patches at every place where they fit, small rectangles of targets, the constants record on its queue. A program that plays every table must play these too. The nodes cannot run them."""
    r, out = random.Random(seed), []
    for i in range(n):
        x = r.getrandbits(512)
        q, t = 0, r.choice([ALL_TILES, ALL_VECS, ALL_ENG, (1 << r.randrange(1, 9), 1 << r.choice([1, 2, 3, 4, 8, 9, 10, 11])), (0x1E, 0x18), (0x1FE, 1 << 9), (1 << r.randrange(1, 9), 1 << 6)])
        if t[0] == 1: q = r.randrange(3)
        x |= q << ENT["queue"][0] | t[0] << ENT["xm"][0] | t[1] << ENT["ym"][0]
        for p in range(4):
            x |= r.randrange(16) << ENT[f"p{p}_word"][0] | r.randrange(17) << ENT[f"p{p}_bit"][0] | r.choice([0, 1, r.getrandbits(16), 0x8000, 0xFFFF]) << ENT[f"p{p}_mul"][0]
        out.append(x)
    return Table(out, (END, 0x8001))                                     # the test feeds the counter


if __name__ == "__main__":
    from collections import Counter
    for name, t, per in (("M4", m4(3), 26), ("V4.1-Flash", v41(2), 116), ("copies", copies(), None), ("wild", wild(), None)):
        k = Counter("eng" if field(e, "xm") == 1 else "vec" if field(e, "ym") & 64 else "tile" for e in t.entries)
        print(name, len(t.entries), "records", len(t.image()), "bytes", dict(k), "largest growth of a counter in a step", max(t.grow.values(), default=0))
        assert expect(t.entries[5], 0).data == t.entries[5] & (1 << 512) - 1
        if per: assert (len(t.entries) - (5 if per == 116 else 2)) % per == 0
