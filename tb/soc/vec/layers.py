"""Whole steps of the two small models on one vector tile. The table comes from tools/soc/mktable.py, what every node does with it from tools/soc/soc_ref.py; the other nodes only wait, write and count (env.h). The tile gets the list before the first
step (programs over the registers, frequencies, counters), the request tables and all its records as the controller sends them."""
import struct

import numpy as np

import build
import refvec as F


def layers(z, seed, model="demo_a", waves=1, steps=1, few=None):
    MK, SR = F.module("mktable", "tools/soc/mktable.py"), F.module("soc_ref", "tools/soc/soc_ref.py")
    U = MK.U
    first, blob = build.programs()
    t = MK.make(model, "demo", waves, few, program=bytes(first) + blob)
    mem = SR.load(t, SR.random_data(model, seed))
    before = {k: v.copy() for k, v in mem.half.items()}
    table = lambda: {(h, r): (e.base, e.len, e.live, e.fbase, e.cap, e.acc) for (d, h), l in mem.table.items() for r, e in enumerate(l) if e}
    where = t.region("numbers")["base"]
    count = SR.ceil(t.die.tokens * 4, 256) * 4
    tabs, nums = [table()], []
    p = SR.Play(t, mem, None, True)
    for n in range(steps):
        p.play(n)
        SR.between_steps(t, mem, {T: (x, ok) for s, _, _, T, x, ok in p.log.tokens if s == n})
        tabs.append(table()); nums.append(np.array(mem.get(0, 0, where, count)))
    me = (0, z.x, z.y)
    sc = F.Scene(z, seed)
    mine = sorted((r for r in p.log.traffic if r.node == me), key=lambda r: (r.step, r.no))
    blocks = {(q.port[1], int(t.die.block(q.port[2], q.word >> 4))) for r in mine for q in r.ask}
    for h, b in blocks: sc.set(0, h, 64 * b, before[0, h][4096 * b:4096 * b + 4096])
    sc.begin()
    for q in t.setup:
        if q.xm >> z.x & 1 and q.ym >> z.y & 1: sc.step(F.S_PKT, 0, pkt=sc.packet(q.kind, q.addr, q.data, q.extra, q.xm, q.ym))
    def tables(old, new):
        for (h, r), e in new.items():
            a, b = (sum(v << s for v, s in zip(x, (0, 32, 63, 64, 96, 112))) if x else -1 for x in (old.get((h, r)), e))
            for i in range(4):
                if a < 0 or (a ^ b) >> 32 * i & 0xFFFFFFFF: sc.write(0x400 + 0x400 * h + 16 * r + 4 * i, b >> 32 * i & 0xFFFFFFFF)
    tables({}, tabs[0])
    marks = {}                                                          # marks that the engine records of a die have used so far
    for r in sorted(p.log.traffic, key=lambda r: (r.step, r.no)):       # the other nodes
        if r.node == me: continue
        v = int.from_bytes(r.rec, "little")
        f = U.unpack_record(r.kind, v)
        c = [f.get("wait_cnt", 0), f.get("wait_val", 0), f.get("wait2_cnt", 0), f.get("wait2_val", 0), 0, 0]
        if r.kind == "eng_layer":
            marks[r.node] = marks.get(r.node, 0) + f["lasts"]
            c[4:] = 1, marks[r.node] & 0xFFFF
        w = {(q.port[0], q.port[1], int(t.die.block(q.port[2], q.word >> 4)) << 4 | q.word & 15): bytes(q.data) for q in r.hwr}
        part = {}
        for q in r.hwq: part.setdefault((q.port[0], q.port[1], int(t.die.block(q.port[2], q.word >> 4)) << 4 | q.word & 15), {})[q.quarter] = bytes(q.data)
        for k, q in part.items():
            assert len(q) == 4
            w[k] = b"".join(q[i] for i in range(4))
        a = f.get("add_val", 0)
        sc.node(*r.node, cond=c, t=(20, 1500), writes=[(*k, d) for k, d in w.items()], add=(f.get("add_cnt", 0), a), xm=f.get("add_xm", 0), ym=f.get("add_ym", 0), far=f.get("add_far", 0),
                marks=sum(i >> F.CHOF["last"][0] & 1 for q in r.cho for i in q), queue=t.entries[r.no]["queue"])
    end, per = t.end
    for n in range(steps):
        for r in mine:
            if r.step != n: continue
            v = int.from_bytes(r.rec, "little")
            f = {k: F.take(v, F.REC[r.kind], k) for k in F.REC[r.kind]}
            e = F.Effect(len(sc.eff), r.kind, f)
            e.name = U.PROG_AT[f["prog"]]
            sc.step(F.S_PKT, 0, pkt=sc.packet("REC", 0, v))
            sc.eff.append(e)
            e.may = {(q.port[1], q.port[2], q.word + i) for q in r.ask for i in range(q.words)}
            e.hwr = [(q.far, q.port[1], q.port[2], q.word, bytes(q.data)) for q in r.hwr]
            e.event, e.add = list(r.event), [(q.far, q.xm, q.ym, q.counter, q.value) for q in r.add]
            e.cho = [(0, 0, struct.pack("<8Q", *(q + [0] * 8)[:8])) for q in r.cho]
            codes = None
            for q in r.act:                                             # the log of 26 December cuts the codes by blocks of 16 instead of by numbers: the first packet of a token has them all
                if q.codes.size > 128 or codes is None or q.word == start + len(codes): codes, start = q.codes.reshape(-1, 128), q.word
                k = q.codes.ravel() if q.codes.size == 128 else codes[q.word - start]
                e.act.append((0, q.word, b"".join((k[16 * j:16 * j + 16:2] | k[16 * j + 1:16 * j + 16:2] << 4).astype(np.uint8).tobytes() + bytes([int(q.scales[j])]) for j in range(8))))
        sc.wait_count(end, (n + 1) * per)
        if n + 1 < steps:                                               # between two steps: new numbers in memory, new lengths in the tables
            sc.node(0, *z.ctl, cond=(end, (n + 1) * per & 0xFFFF, 0, 0, 0, 0), t=(10, 100), writes=[(0, 0, where // 4 + i, nums[n][256 * i:256 * i + 256].tobytes()) for i in range(count // 4)], add=(1, 1), xm=1 << z.ctl[0], ym=1 << z.ctl[1])
            sc.wait_count(1, n + 1)
            tables(tabs[n], tabs[n + 1])
    sc.quiet()
    sc.read(0x104, 0, "errors")
    sc.read(0x114, len(mine), "records")
    for u in range(z.clusters): sc.read(0x124 + 4 * u, None, f"cycles {u}")
    return sc, dict(still=20000000)
