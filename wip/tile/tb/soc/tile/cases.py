"""Records for the tests: random ones of every form that the first version knows, chains of records that wait for each other, records of the product tables. A Maker hands out places in memory, so nothing overlaps by accident."""
import numpy as np

import tile_ref as T
import world as W

KINDS = [("codes", "codes"), ("small", "small"), ("ties", "ones"), ("ones", "ties"), ("ties", "ties"), ("big", "big"), ("max", "max"), ("zero", "codes"), ("codes", "zero"), ("small", "codes")]      # weights, operands


class Maker:
    def __init__(m, shape, me, seed, counters=False):
        m.z, m.me, m.g = T.SHAPES[shape] if isinstance(shape, str) else shape, me, np.random.default_rng([seed, 2])
        m.mem = T.Mem(seed)
        m.entries, m.tag = [], int(m.g.integers(256))
        m.used = []                                                     # (first, last) unit of all regions
        m.room = 1 << 27 + m.z.port_lg                                  # units of a half: a port has 2^25 words
        m.blocks = (m.room >> 6) - (1 << 16)
        # the world writes all 64 entries: those behind the end of the table of the small die have to be ignored
        m.table = [T.Request(base=int(m.g.integers(m.blocks)), len=int(m.g.integers(0, 60)), live=int(m.g.random() < 0.8), fbase=int(m.g.integers(1 << 25)), cap=int(m.g.integers(1, 9)), acc=int(m.g.integers(32))) for _ in range(64)]
        m.start = list(m.table)
        m.cnt = [0] + [int(m.g.choice([0, 0xFFF0, 0x7FFF, int(m.g.integers(65536))])) if counters else 0 for _ in range(63)]
        m.due = list(m.cnt)                                             # what the counters of this tile will have got when all records so far have ended
        m.before = []                                                   # register writes that come before the next record
        m.bank = 0
        m.last = None                                                   # the matrix before, for `keep`

    def region(m, units, align=4):
        while True:
            a = int(m.g.integers(0, m.room - units)) // align * align
            if all(a + units <= x or a >= y for x, y in m.used):
                m.used.append((a, a + units))
                return a

    # ---- waits and ADDs
    def common(m, wait=None, add=None):
        """wait: None = random; add: None = random"""
        g, z = m.g, m.z
        f = dict(tag=m.tag)
        m.tag = m.tag + 1 & 255
        gate = 0
        if wait != "none" and g.random() < 0.6:
            c = int(g.integers(1, 64))
            f.update(wait_cnt=c, wait_val=m.due[c] + int(g.choice([0, 1, 1, 300])) & 0xFFFF)
            back = [e for e in m.entries if m.to_me(e.rec)]
            if back and g.random() < 0.3:                               # waits for an ADD that this tile itself sends
                c = back[-1].rec["add_cnt"]
                f.update(wait_cnt=c, wait_val=m.due[c])
            elif m.entries and g.random() < 0.3:                        # the ADD comes after an earlier record has ended
                gate = ("end", int(g.integers(max(0, len(m.entries) - 3), len(m.entries))), int(g.integers(1, 300)))
            else:
                gate = int(g.choice([0, 0, 50, 400, 2000]))
        xm, ym = 1 << int(g.integers(10)), 1 << int(g.integers(17))
        if g.random() < 0.5:
            xm, ym = xm | int(g.integers(1 << 10)), ym | int(g.integers(1 << 17))
        if g.random() < 0.3:
            x, y = m.me.xy(z)
            xm, ym = xm | 1 << x, ym | 1 << y
        f.update(add_cnt=int(g.integers(1, 64)), add_val=int(g.choice([1, 1, 255, 0, int(g.integers(1, 256))])), add_xm=xm, add_ym=ym, add_far=int(g.integers(0, 3)) if z.die else 0)
        return f, gate

    def to_me(m, r):
        x, y = m.me.xy(m.z)
        return r["add_val"] and r["add_far"] != 1 and r["add_xm"] >> x & 1 and r["add_ym"] >> y & 1 and r["add_cnt"]

    def put(m, kind, f, gate, units=None, kinds=("codes", "codes"), query="q0.3"):
        rec = T.Rec(kind, **f)
        m.mem.weights, m.mem.codes, m.mem.query = *kinds, query
        e = W.entry(m.z, m.me, m.mem, rec, m.table, gate, units)
        e.before, m.before = m.before, []
        e.n = len(m.entries)
        m.entries.append(e)
        c = rec["wait_cnt"]
        if c:
            m.due[c] = m.due[c] + max(0, W.signed16(rec["wait_val"] - m.due[c])) & 0xFFFF
        if m.to_me(rec):
            m.due[rec["add_cnt"]] = m.due[rec["add_cnt"]] + rec["add_val"] & 0xFFFF
        return e

    # ---- matrices
    def matrix(m, work=1, most=2000, kinds=None, wait=None, **over):
        """work: 1 the tile has something to do, 0 it has not, None as it comes. most: beats"""
        g, z = m.g, m.z
        keep = m.last is not None and not over and g.random() < 0.25
        f, gate = m.common(wait)
        e4 = int(g.random() < 0.35)
        size = 1 if e4 else 2
        while True:
            line = int(g.choice([1, 2, 4, 8, 12, 16]))                  # units that a tile makes per token
            beats = int(g.choice([1, 2, 4, 8, 16, 20, 32, 36, 40, 64, 80, 112, 128, 3, 5, 7]))
            if line * 64 // size * beats <= most and line * 64 // size >= 2:
                break
        outs = line * 64 // size
        own = int(z.die and g.random() < 0.4)
        gx, gy = int(g.integers(0, z.cols.bit_length())), int(g.integers(0, len(z.tile_y[0]).bit_length()))
        N, mi, gn, rects = T.rectangle(z, m.me, T.Rec("tile_mat", gx=gx, gy=gy))
        top = 7 if own else 15
        if work is None:
            work = int(g.random() < 0.7)
        if work:
            s = int(g.integers(0, top + 1))
            sfirst, slast = s - gn, min(top, s + int(g.integers(0, 3)))
            if sfirst + rects - 1 > slast and g.random() < 0.5: slast = min(top, sfirst + rects - 1)
        elif gn == 0 or g.random() < 0.5 and rects > 1:                 # behind the last set
            sfirst = int(g.integers(0, top + 1)) - gn
            slast = sfirst + gn - 1
            if slast < 0: sfirst, slast = -gn - 1, max(0, rects - gn - 2)
        else:                                                           # before the first one
            sfirst, slast = -gn - 1 - int(g.integers(0, 3)), top
        f.update(gx=gx, gy=gy, e4=e4, own=own, both=int(z.die and g.random() < 0.3), sfirst=sfirst, slast=slast, beats1=beats - 1, outs=outs, bank=m.bank)
        near = beats <= 2 and g.random() < 0.7                          # two or four rows share a word of 256 bytes, so they stand side by side
        step = beats if near else -(-beats // 4) * 4
        F = N * (2 if own else 1 << z.die + z.half)
        lines = 1 << z.lg - z.half + 4
        xshare = 0 if g.random() < 0.6 else step
        xstep = step * int(g.choice([1, 1, 2])) if not xshare else step * F
        if near: xshare, xstep = xshare * lines, beats
        f.update(xshare=xshare, xstep=xstep, xbase=m.region(max(xstep * lines, xshare * F) + 4))
        if line < 4 or g.random() < 0.5:
            tstep, lstep = line, line * lines
        else:
            tstep, lstep = line * F, line
        blocks = -(-outs * beats // 64)
        bstep = blocks + int(g.integers(0, 2))
        f.update(tstep=tstep, lstep=lstep, dest=m.region(max(tstep * lines, lstep * F) + 4), bstep=bstep, base=m.region(64 * bstep * N, 64))
        f.update(over)
        if keep:                                                        # the same operands once more, other weights
            old = m.last.rec
            for n in ("gx", "gy", "own", "sfirst", "slast", "beats1", "xshare", "xstep", "xbase", "bank"): f[n] = old[n]
            f["keep"] = 1
            beats, N = f["beats1"] + 1, 1 << f["gx"] + f["gy"]
            blocks = -(-outs * beats // 64)
            while outs * beats > max(most, 2 * beats): line //= 2; outs = line * 64 // size
            f.update(outs=outs, bstep=blocks, base=m.region(64 * blocks * N, 64))
            F = N * (2 if f["own"] else 1 << z.die + z.half)
            f.update(tstep=line, lstep=line * lines, dest=m.region(line * lines * F + 4))
        k = kinds or KINDS[int(g.integers(len(KINDS)))]
        if keep: k = k[0], m.last.kinds[1]
        beats, outs = f["beats1"] + 1, f["outs"]
        if "rexp" not in f:                                             # so that results fall into the range of the format
            big = {"codes": 14, "small": 0, "big": 17.6, "max": 17.6, "ones": 0, "ties": 3, "zero": 0}
            typical = big[k[0]] + big[k[1]] + (0.5 if k[0] != "max" else 1) * np.log2(64 * beats)
            f["rexp"] = int(np.clip((-(typical // 2) if e4 else 0) + int(g.integers(-4, 5)), -32, 31)) if g.random() < 0.9 else int(g.integers(-32, 32))
        e = m.put("tile_mat", f, gate, kinds=k)
        e.kinds = k
        if not e.job.idle:
            m.last, m.bank = e, 1 - f["bank"]
        elif not keep: m.last = None if f["bank"] != m.bank else m.last
        return e

    # ---- attention
    def attention(m, work=1, most=8, wait=None, q=None, **over):
        """most: blocks per token"""
        g, z = m.g, m.z
        f, gate = m.common(wait)
        while True:
            Hg = int(g.choice([z.rows, z.rows, z.rows // 2, 3]))
            glg = int(g.integers(0, 2))
            gx, gy = int(g.integers(0, z.cols.bit_length())), int(g.integers(0, len(z.tile_y[0]).bit_length()))
            N, mi, gn, rects = T.rectangle(z, m.me, T.Rec("tile_att", gx=gx, gy=gy))
            qn = q or int(g.integers(1, 9))
            Tg = qn
            if N < Tg: continue
            S = N // Tg
            if (mi // Tg < S) or not work: break
        at = gn * S + mi // Tg                                          # my line of the list less nfirst
        live = [r for r in range(z.reqs) if m.table[r].live]
        if not work: live = [r for r in range(z.reqs) if not m.table[r].live] + [z.reqs, z.reqs + 6]                    # not in use, or behind the table
        rho = int(g.choice(live))
        if not work and g.random() < 0.5 and at: L = -int(g.integers(1, at + 1))
        else: L = rho << glg | int(g.integers(1 << glg))
        e4 = int(g.random() < 0.5)
        heads, lines = Hg << glg, 1 << z.lg - z.half + 4
        vb = 4 if e4 else 8
        top = int(g.integers(1, most + 1))
        f.update(gx=gx, gy=gy, e4=e4, both=int(z.die and g.random() < 0.4), srca=1, chosen=1, causal=int(g.random() < 0.8), q1=qn - 1, glg=glg, tg1=Tg - 1, p1=0, hg1=Hg - 1, beats1=3, kesize=4, voff=1, outs=192, unit=4, nfirst=L - at, bank=m.bank,
                 koff=int(g.integers(0, 100)), kstep=int(g.integers(0, 9)), c=int(g.choice([47274, 47274, 33000, 65535])), k=int(g.choice([25, 25, 24, 26])), rexp=int(g.integers(-4, 5)) - (2 if e4 else 0), top=top)
        qstep, listep = 4 * heads * int(g.integers(1, 3)), 4 * -(-top // 32) * (1 << glg)
        if glg == 0 and top <= 16: listep = 1 if top <= 8 else 2        # lists of several tokens in one word
        f.update(qstep=qstep, qbase=m.region(qstep * lines), listep=listep, lgstep=-(-top // 32), list=m.region(listep * lines + 64), tstep=vb * heads, dest=m.region(vb * heads * lines))
        f.update(over)
        rec = T.Rec("tile_att", **f)
        j = T.plan(z, m.me, rec, m.table)
        units = None
        if not j.idle:
            have = j.att["seen"]                                        # entries that count
            all_units = -(-have // 16)
            n = min(top, all_units)
            units = [int(u) for u in g.permutation(all_units)[:n]]
            while len(units) < top: units.append(all_units + int(g.integers(0, 50)))        # short list: units behind the token's own one
            if g.random() < 0.5: units.sort()
            else: g.shuffle(units)
        e = m.put("tile_att", f, gate, units=units, query=str(g.choice(["q0.05", "q0.3", "q1", "q4"])))
        if not e.job.idle:
            m.last, m.bank = None, 1 - f["bank"]
        return e

    def error(m, **over):
        """a form that the first version refuses"""
        f, gate = m.common()
        n = int(m.g.integers(7))
        if n >= 5:                                                      # steps that do not fit to words of 256 bytes
            c = dict(beats1=7, outs=128, slast=15, xstep=8, tstep=4, lstep=1024)
            c.update([dict(xstep=6), dict(beats1=0, xstep=2), dict(beats1=1, xstep=1), dict(xbase=2), dict(xshare=9), dict(dest=1), dict(lstep=1026), dict(tstep=5), dict(outs=32, tstep=2), dict(outs=64, tstep=4)][int(m.g.integers(10))])
            return m.put("tile_mat", {**f, **c}, gate)
        if n == 0: return m.put("tile_scan", {**f, "gx": 0, "gy": 0}, gate)
        if n == 1: return m.put("tile_state", {**f, "outs": 64}, gate)
        if n == 2: return m.put("tile_mat", {**f, "wconv": int(m.g.integers(1, 3)), "beats1": 7, "outs": 128, "slast": 15}, gate)
        a = dict(srca=1, chosen=1, causal=1, hg1=m.z.rows - 1, beats1=3, kesize=4, voff=1, outs=192, unit=4, top=4)
        a.update([dict(chains=1), dict(kesize=8), dict(srcb=1), dict(outs=256), dict(beats1=7), dict(voff=2), dict(unit=0), dict(sink=1), dict(bias=1), dict(chosen=0)][int(m.g.integers(10))])
        return m.put("tile_att", {**f, **a}, gate)

    def next_step(m):
        """the controller changes the table of requests when all records before have ended"""
        g = m.g
        for rho in range(64):
            if g.random() < 0.7:
                q = m.table[rho]
                m.table = list(m.table)
                m.table[rho] = T.Request(q.base if g.random() < 0.8 else int(g.integers(m.blocks)), q.len + int(g.integers(0, 9)), int(g.random() < 0.8), q.fbase, q.cap, int(g.integers(32)))
                v = W.put(W.REQTAB, **m.table[rho].__dict__)
                for i in range(4):
                    m.before.append((T.R.REGS["REQTAB1" if m.me.half else "REQTAB"] + 16 * rho + 4 * i, v >> 32 * i & 0xFFFFFFFF))


def mixed(shape, me, seed, n=12, most=2000, blocks=8, only=None, errors=True):
    """n records of all kinds"""
    m = Maker(shape, me, seed, counters=True)
    steps = 0
    while len(m.entries) < n:
        r = m.g.random()
        if only == "mat" or only is None and r < 0.5: m.matrix(work=None if r < 0.25 else 1, most=most)
        elif only == "att" or only is None and r < 0.9: m.attention(work=int(m.g.random() < 0.8), most=blocks)
        elif errors: m.error()
        if len(m.entries) > n // 2 * (steps + 1) and only != "mat":
            m.next_step()
            steps += 1
    return m


def shared(shape, me, seed, n=8, most=600):
    """matrices without waits in which as many rectangles as possible work at the same time"""
    m = Maker(shape, me, seed)
    while len(m.entries) < n:
        own = int(m.z.die and m.g.random() < 0.4)
        m.matrix(work=1, most=most, wait="none", kinds=("codes", "codes"), own=own, sfirst=0, slast=7 if own else 15, xshare=0)
    return m


def again(m, me, seed):
    """the same records for another tile"""
    o = Maker(m.z, me, seed)
    o.g = np.random.default_rng([seed, 4])
    o.table, o.start = list(m.start), list(m.start)
    o.cnt, o.due = list(m.cnt), list(m.cnt)
    for e in m.entries:
        assert not e.before and e.rec.kind == "tile_mat"
        o.put(e.rec.kind, dict(e.rec), 0, kinds=("codes", "codes"))
    return o


def slices(shape, me, seed, n=16, wait=None):
    """Matrices in slices: every tile works in one record out of four and gets the weights of the other three without having asked (6.4). Short records, so the tile runs ahead of the others."""
    m = Maker(shape, me, seed)
    z, g = m.z, m.g
    while len(m.entries) < n:
        gx, gy = [(0, 0), (1, 0), (0, 1)][int(g.integers(3))]
        N, mi, gn, rects = T.rectangle(z, me, T.Rec("tile_mat", gx=gx, gy=gy))
        turns = min(4, rects)
        per = rects // turns                                            # sets of a slice
        beats, outs = int(g.choice([4, 16, 40])), int(g.choice([32, 128, 256]))
        blocks = -(-beats * outs // 64)
        for i in range(turns):                                          # rectangles i per .. i per + per - 1 work in slice i
            f, gate = m.common(wait)
            lines, F = 1 << z.lg - z.half + 4, N << z.die + z.half
            m.put("tile_mat", dict(f, gx=gx, gy=gy, sfirst=-i * per, slast=min(per, 16) - 1, beats1=beats - 1, outs=outs, bank=len(m.entries) & 1, bstep=blocks, base=m.region(64 * blocks * N, 64), xstep=beats, xbase=m.region(beats * lines + 4),
                                   tstep=outs // 32, lstep=outs // 32 * lines, dest=m.region(outs // 32 * lines * F + 4), rexp=-9), gate)
    return m


def rate(shape, me, seed, what="mat", n=5, beats=112, outs=256, blocks=64):
    """Long records that may all start at once: how busy are the rows?"""
    m = Maker(shape, me, seed)
    m.table = m.start = [T.Request(base=int(m.g.integers(m.blocks)), len=20000, live=1, cap=20) for _ in range(64)]
    z = m.z
    for i in range(n):
        gx, gy = 1, 1
        N, mi, gn, rects = T.rectangle(z, me, T.Rec("tile_mat", gx=gx, gy=gy))
        lines, F = 1 << z.lg - z.half + 4, N << z.die + z.half
        if what == "mat":
            f = dict(gx=gx, gy=gy, sfirst=0, slast=15, beats1=beats - 1, outs=outs, bank=i & 1, bstep=-(-beats * outs // 64), base=m.region(64 * -(-beats * outs // 64) * N, 64), xstep=-(-beats // 4) * 4, xbase=m.region((beats + 4) * lines),
                     tstep=outs // 32, lstep=outs // 32 * lines, dest=m.region(outs // 32 * lines * F + 4), rexp=-9)
            m.put("tile_mat", dict(m.common("none")[0], **f), 0, kinds=("small", "small"))
        else:
            S, at = 1, gn                                               # a rectangle of eight tiles for eight tokens of a request, as M4 has it
            gx, gy = 2, 1
            N, mi, gn, rects = T.rectangle(z, me, T.Rec("tile_att", gx=gx, gy=gy))
            f = dict(gx=gx, gy=gy, e4=1, both=z.die, srca=1, chosen=1, causal=1, q1=7, tg1=7, hg1=z.rows - 1, beats1=3, kesize=4, voff=1, outs=192, unit=4, nfirst=int(m.g.integers(0, 32)), bank=i & 1, c=47274, k=25, rexp=-2, top=blocks,
                     qstep=4 * z.rows, qbase=m.region(4 * z.rows * lines), listep=16, list=m.region(16 * lines), tstep=4 * z.rows, dest=m.region(4 * z.rows * lines))
            units = sorted(int(u) for u in m.g.permutation(20000 // 16)[:blocks])
            m.put("tile_att", dict(m.common("none")[0], **f), 0, units=units, query="q0.3")
    return m


def world(m, seed, **how):
    return W.World(m.z, m.me, m.mem, m.entries, m.start, seed=seed, cnt=m.cnt, **how)


HOW = {                                                                 # how the memory and the network behave
    "calm": dict(lat=(20, 60), form="burst", ack=(20, 160)),
    "mixed": dict(lat=(20, 600), form="spread", ack=(20, 400), others=(-300, 300), stall=(0.05, 4), sstall=(0.05, 4), gap=0.2),
    "hold": dict(lat=(20, 1800), form="hold", ack=(20, 2000), others=(0, 100)),
    "turn": dict(lat=(20, 600), form="turn", ack=(150, 350)),
    "stops": dict(lat=(20, 100), form="spread", ack=(1, 30), stall=(0.02, 100), sstall=(0.02, 100)),
    "slow": dict(lat=(100, 1800), form="burst", ack=(300, 2000), others=(-1000, 1000), gap=0.5),
    "order": dict(lat=(20, 200), form="spread", ack=(20, 400), others=(0, 100), order=True),                      # the other tiles of a group are as late as they may be
    "rate600": dict(lat=(150, 600), form="burst", ack=(150, 350), others=(0, 0)),                                # for the busy share: the others of a group ask at the same time
    "rate1800": dict(lat=(300, 1800), form="burst", ack=(150, 350), others=(0, 0)),
    "last600": dict(lat=(600, 600), form="burst", ack=(350, 350), others=(0, 0)),                                # every answer takes the longest time
    "last1800": dict(lat=(1800, 1800), form="burst", ack=(350, 350), others=(0, 0)),
}
MANNERS = ["calm", "mixed", "hold", "turn", "stops", "slow"]


def tile(shape, g):
    z = T.SHAPES[shape] if isinstance(shape, str) else shape
    return T.Tile(int(g.integers(1 << z.die)), int(g.integers(z.halves)), int(g.integers(z.cols)), int(g.integers(len(z.tile_y[0]))))
