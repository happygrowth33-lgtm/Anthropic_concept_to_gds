#!/usr/bin/env python3
"""Inputs of the bench of the small compute die, from the table generator and the reference; nothing here comes from the RTL.

  python prep.py FOLDER --model demo_a --waves 1 --steps 2 --seed 1 [--layers N]

FOLDER gets
  play.bin       every record on every node with all its packets and their bytes (nodes.h reads it: nodes that replay the reference)
  port0.bin ..   the memory of every port before the first step, place after place;  valid0.bin ..: one byte per 256-byte word, 1 = the loader has written it
  flash.bin      the pages of the flash: channel, lane, page
  ref.pkl        what check.py compares with: records, packets, writes, tokens, memory at the end
"""
import argparse
import pickle
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "tools/soc"))
import mktable                                                          # noqa: E402
import rules as U                                                       # noqa: E402
import soc_ref                                                          # noqa: E402

FREE = 0xFFFFFFFF
CLS = dict(tile=0, vec=1, eng=2)


class Marked(soc_ref.Memory):
    """the memory with a mark for every unit of 64 bytes that somebody has written"""

    def __init__(s, z, top):
        super().__init__(z, top)
        s.mark = {k: np.zeros(top, np.uint8) for k in s.half}

    def put(s, d, h, a, b):
        super().put(d, h, a, b)
        n = len(b) if isinstance(b, (bytes, bytearray)) else np.ascontiguousarray(b).view(np.uint8).size
        s.mark[d, h][a:a + U.ceil(n, 64)] = 1


def tile_place(z, h, x, y):
    """place of a word of an attention tile at a port, soc.md 5.5: 32 h + 8 (row in the half) + x - 1, in every mesh"""
    return 32 * h + 8 * z.tile_y[h].index(y) + x - 1


def ports_of(z, m, what):
    """what[half] (bytes per unit) sorted by ports: {port: array}"""
    n = m.top // U.BLOCK
    return {p: what.reshape(n, -1)[z.block(p, np.arange(n >> z.port_lg))].ravel() for p in range(z.ports)}


def make(model, waves, steps, seed, layers=None, table=None, data=None):
    """table, data, memory before and after, log of the reference with all packets; everything for one die with one half"""
    t = table or mktable.make(model, "demo", waves, layers)
    z = t.die
    assert (z.D, z.H, z.ports) == (1, 1, 2)
    data = data or soc_ref.random_data(model, seed)
    keep = soc_ref.Memory
    soc_ref.Memory = Marked                                             # the loader of the reference makes its memory itself
    try: mem = soc_ref.load(t, data)
    finally: soc_ref.Memory = keep
    first, marks = {k: v.copy() for k, v in mem.half.items()}, {k: v.copy() for k, v in mem.mark.items()}
    tables = [{k: [None if e is None else NS(**vars(e)) for e in v] for k, v in mem.table.items()}]
    numbers = []
    play = soc_ref.Play(t, mem, None, True)
    r = t.region("numbers")
    for n in range(steps):                                              # as soc_ref.run(), and what the controller leaves between the steps is kept
        play.play(n)
        soc_ref.between_steps(t, mem, {T: (x, ok) for s, _, _, T, x, ok in play.log.tokens if s == n})
        tables.append({k: [None if e is None else NS(**vars(e)) for e in v] for k, v in mem.table.items()})
        numbers.append(mem.get(0, 0, r["base"], r["units"]).copy())
    for q in play.log.traffic:
        for w in q.hwr:
            if w.place is not None: w.place = tile_place(z, 0, q.node[1], q.node[2])
    return NS(t=t, z=z, data=data, mem=mem, first=first, marks=marks, log=play.log, steps=steps, tables=tables, numbers=numbers, model=model, waves=waves, seed=seed)


def words(*v): return np.array([int(i) & FREE for i in v], "<u4").tobytes()


def play_file(r):
    """records in the order of the table for each step, all nodes; then what the controller does itself"""
    z, t, out = r.z, r.t, []
    kinds = dict(BLK=0, OPR=1, VEC=2, HRD=3)
    at = lambda port: z.port_node(port[1], port[2])
    seen = 0
    for q in sorted(r.log.traffic, key=lambda q: (q.step, q.no, q.node[2], q.node[1])):
        e = t.entries[q.no]
        cls = CLS[U.CLASS[q.kind]]
        b = [words(q.step, q.no, q.node[1], q.node[2], cls, e["queue"], e["xm"], e["ym"], len(q.ask), len(q.hwr), len(q.hwq), len(q.act), len(q.cho), len(q.event), len(q.add), q.no == len(t.entries) - 1), q.rec]
        for a in q.ask: b += [words(*at(a.port), a.word, a.words, kinds[a.kind], a.xm, a.ym, FREE if a.place is None else a.place, a.members, a.gidx, a.conv), a.data.tobytes()]
        for w in q.hwr: b += [words(*at(w.port), w.word, FREE if w.place is None else w.place, w.far), w.data.tobytes()]
        for w in q.hwq: b += [words(*at(w.port), w.word, w.quarter, w.coll, w.cplace, w.single), w.data.tobytes()]
        for a in q.act:
            x = 0
            for i in range(8): x |= (sum(int(c) << 4 * k for k, c in enumerate(a.codes[16 * i:16 * i + 16])) | int(a.scales[i]) << 64) << 72 * i
            b += [words(a.word), x.to_bytes(72, "little")]
        for c in q.cho: b += [words(len(c)), b"".join(int(v).to_bytes(8, "little") for v in c)]
        b += q.event
        for a in q.add: b += [words(a.xm, a.ym, a.far, a.counter, a.value)]
        out += b
        seen += 1
    setup = b"".join(words(k.xm, k.ym, U.KIND[k.kind], k.addr) + int(k.extra).to_bytes(8, "little") + int(k.data).to_bytes(64, "little") for k in t.setup)
    reg = t.region("numbers")
    between = []
    for n in range(r.steps):                                            # the numbers of the next step, 64 bytes each, word of the controller's collector in turn
        for i in range(reg["units"]):
            u = reg["base"] + i
            between.append(words(n, *z.port_node(0, int(z.port(u >> 6))), int(z.place(u >> 6)) << 4 | u >> 2 & 15, u & 3) + r.numbers[n][64 * i:64 * i + 64].tobytes())
    ends = [words(t.end[0], t.end[1])]
    head = words(0x31444944, z.cols + 1, len(z.tile_y[0]) + 2, r.steps, len(t.entries), seen, len(t.setup), len(between), z.ctl[0], z.ctl[1], z.vec_y, r.mem.top // U.BLOCK >> z.port_lg)
    return head + ends[0] + setup + b"".join(between) + b"".join(out)


def write(r, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "play.bin").write_bytes(play_file(r))
    for p, b in ports_of(r.z, r.mem, r.first[0, 0]).items(): b.tofile(folder / f"port{p}.bin")
    valid = {p: b.reshape(-1, 4).min(1) for p, b in ports_of(r.z, r.mem, r.marks[0, 0]).items()}
    for p, b in valid.items(): b.tofile(folder / f"valid{p}.bin")
    if r.mem.flash:
        with open(folder / "flash.bin", "wb") as f:
            pages = next(iter(r.mem.flash.values())).shape[1]
            f.write(words(0x48534C46, r.z.nch, 4, pages))
            for c in range(r.z.nch): f.write(np.ascontiguousarray(r.mem.flash[0, c]).tobytes())
    t = r.t
    keep = NS(model=r.model, waves=r.waves, seed=r.seed, steps=r.steps, entries=t.entries, setup=[vars(k) for k in t.setup], end=tuple(t.end), traffic=r.log.traffic, tokens=r.log.tokens, writes=r.log.writes, tables=r.tables, numbers=r.numbers, plan=t.plan,
              first=ports_of(r.z, r.mem, r.first[0, 0]), last=ports_of(r.z, r.mem, r.mem.half[0, 0]), valid=valid, border=t.border, top=t.top, fixed={k: dict(t.region(k)) for k in ("image", "numbers", "requests")})
    with open(folder / "ref.pkl", "wb") as f: pickle.dump(keep, f, protocol=5)
    return keep


def arguments(p):
    p.add_argument("--model", default="demo_a")
    p.add_argument("--waves", type=int, default=1)
    p.add_argument("--steps", type=int, default=2)
    p.add_argument("--layers", type=int)
    p.add_argument("--seed", type=int, default=1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder")
    arguments(p)
    a = p.parse_args()
    r = make(a.model, a.waves, a.steps, a.seed, a.layers)
    write(r, a.folder)
    print(f"{a.model}, {a.waves} waves, {a.steps} steps, seed {a.seed}: {len(r.t.entries)} records, {len(r.log.traffic)} on nodes, {len(r.t.setup)} packets of the set-up, {len(r.log.tokens)} tokens")
