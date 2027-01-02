#!/usr/bin/env python3
"""Compares the log of a run with the reference. The log has every packet at every socket of the network (mem.log, sec.log: nodes.h, class Log), so it does not matter which nodes were real.

  python check.py FOLDER [--quiet]            FOLDER as prep.py made it, plus mem.log, sec.log, end0.bin, end1.bin of the run

Checked (soc.md 5.3, 5.5, 6.4, 7, 8):
  net     every packet arrives once at every node of its mask and nowhere else, unchanged, in the order of its sender
  place   nothing is sent without a place at its target, no place is used twice or given back twice, at the end all are free
  read    only words are asked for that a running record of this node reads in the reference and that somebody has written; every answer has the bytes that stood in the memory, and those of the reference
  write   every word and every quarter is that of the reference: record, node, port, word, bytes; none is missing, none too many
  start   a record sends nothing before its counters allow it
  end     an ADD leaves after the last acknowledgement of its record, once, with the right counter, value and targets
  table   the controller sends the set-up and then every entry of every step in order, patched, to the right nodes
  token   events of type 2 carry the tokens of the reference
  memory  at the end every word that anybody could have touched is that of the reference
"""
import argparse
import pickle
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "tools/soc")]
import rules as U                                                       # noqa: E402

MEM = np.dtype([("t", "<u8"), ("seq", "<u4"), ("node", "u1"), ("out", "u1"), ("pad", "<u2"), ("w", "<u4", (67,)), ("z", "<u4")])
SEC = np.dtype([("t", "<u8"), ("seq", "<u4"), ("node", "u1"), ("out", "u1"), ("pad", "<u2"), ("w", "<u4", (20,))])
BLK, OPR, HWR, VEC = range(4)
REQ, ADD, ACK, REC, REG, HWQ, HRD, ACT, CHO = range(9)
KEY = np.random.default_rng(5).integers(0, 1 << 63, 80, dtype=np.uint64) * np.uint64(2) + np.uint64(1)      # odd: one wrong bit always changes the sum


def soc_word(e, i): return (e.base, e.len | e.live << 31, e.fbase, e.cap | e.acc << 16)[i]             # word of an entry of a request table, soc.md 7


def digest(w, first=0):
    """sum of words times odd numbers modulo 2^64; w[.., n] of 32 bits. The digest of a word of 256 bytes is the sum of those of its quarters"""
    return (np.asarray(w).astype(np.uint64) * KEY[first:first + w.shape[-1]]).sum(-1, dtype=np.uint64)


def quarters(b):
    """bytes of a port -> digests [word, quarter]"""
    w = np.frombuffer(b, "<u4").reshape(-1, 4, 16) if isinstance(b, bytes) else b.view("<u4").reshape(-1, 4, 16)
    return np.stack([digest(w[:, q], 16 * q) for q in range(4)], 1)


def load_ref(folder):
    """what prep.py has kept; the memory before and after stands beside it: port{p}.bin and the units that have changed"""
    folder = Path(folder)
    with open(folder / "ref.pkl", "rb") as f: r = pickle.load(f)
    if not hasattr(r, "last"):
        r.first = {p: np.fromfile(folder / f"port{p}.bin", np.uint8) for p in r.valid}
        r.last = {}
        for p, (at, units) in r.changed.items():
            r.last[p] = r.first[p].copy()
            r.last[p].reshape(-1, 64)[at] = units
    return r


class Check:
    def __init__(s, folder, z=None, limit=12, keep=None):
        s.dir, s.errors, s.count, s.limit, s.notes = Path(folder), [], Counter(), limit, []
        s.ref = keep or load_ref(folder)
        s.z = z or U.die("demo")
        z = s.z
        s.ports = {z.port_node(0, p): p for p in range(z.ports)}
        s.tiles = {(x, y): (h, c, p) for h, c, p, x, y in z.tile_nodes(0)}
        s.vecs = {(x, z.vec_y): x - 1 for x in range(1, z.vecs + 1)}
        s.engs = {tuple(n): h for h, n in enumerate(z.engine)}
        s.ctl = tuple(z.ctl)
        s.nodes = {**{n: "port" for n in s.ports}, **{n: "tile" for n in s.tiles}, **{n: "vec" for n in s.vecs}, **{n: "eng" for n in s.engs}, s.ctl: "ctl"}
        s.now = 0

    def bad(s, what, text):
        s.count[what] += 1
        if s.count[what] <= s.limit: s.errors.append(f"{what:6s} {s.now / 1e6:9.3f} us  {text}")

    # -------------------------------------------------------------------------------------------- the reference, sorted by node
    def expect(s):
        z, r = s.z, s.ref
        s.recs = {n: [] for n in s.nodes}
        for q in sorted(r.traffic, key=lambda q: (q.step, q.no)):
            n, e = q.node[1:], r.entries[q.no]
            at = lambda p: z.port_node(p[1], p[2])
            k = NS(step=q.step, no=q.no, node=n, kind=q.kind, rec=q.rec, queue=e["queue"], reads={}, writes={}, quart={}, act=Counter(), cho=Counter(), event=Counter(), add=[(a.xm, a.ym, a.far, a.counter, a.value) for a in q.add],
                   come=None, start=None, stop=None, seen=set(), wrote=0, acked=0, fields=0, answered=0, n_ask=len(q.ask), data={}, first_write=None, back=None, words=0)
            v = int.from_bytes(q.rec, "little")
            k.wait = [(v >> 32 & 63, v >> 38 & 0xFFFF)] + ([(v >> 96 & 63, v >> 102 & 0xFFFF)] if s.nodes[n] == "vec" else [])
            k.unit = v >> 2 & 3 if s.nodes[n] == "vec" else 0
            for a in q.ask:
                h = digest(np.frombuffer(a.data.tobytes(), "<u4").reshape(-1, 64))
                for i in range(a.words): k.reads[at(a.port), a.word + i] = int(h[i])
            for w in q.hwr: k.writes[at(w.port), w.word] = (int(digest(np.frombuffer(w.data.tobytes(), "<u4"))), w.place)
            for w in q.hwq: k.quart[at(w.port), w.word, w.quarter] = int(digest(np.frombuffer(w.data.tobytes(), "<u4"), 16 * w.quarter))
            for w, codes, scales in s.act_words(q): k.act[w, s.act_packet(codes, scales)] += 1
            for c in q.cho: k.cho[tuple(c)] += 1
            for e2 in q.event: k.event[e2] += 1
            s.recs[n].append(k)
        s.by_no = defaultdict(list)
        for n in s.recs:
            for k in s.recs[n]: s.by_no[k.step, k.no].append(k)
        s.reader = {n: defaultdict(list) for n in s.nodes}              # who reads a word, who writes it: records in order
        s.writer = {n: defaultdict(deque) for n in s.nodes}
        for n in s.recs:
            for k in s.recs[n]:
                for a in k.reads: s.reader[n][a].append(k)
                for a in k.writes: s.writer[n][a].append(k)
                for a in k.quart: s.writer[n][a].append(k)
        first = {p: s.ref.first[p] for p in s.ports.values()}
        s.memory = {n: quarters(first[p]) for n, p in s.ports.items()}  # digests of the quarters as they stand now
        s.valid = {n: s.ref.valid[p].astype(bool).copy() for n, p in s.ports.items()}
        s.changed = {n: {} for n in s.ports}                            # word -> times of its writes
        s.setup = [(k["xm"], k["ym"], U.KIND[k["kind"]], k["addr"], int(k["extra"]), int(k["data"])) for k in s.ref.setup]
        s.table_of = [{(16 * h + 0) * 16 + 4 * rho + i: soc_word(e, i) for (d, h), v in t.items() for rho, e in enumerate(v) if e is not None for i in range(4)} for t in s.ref.tables]
        s.have = {n: {} for n in s.nodes}                               # request table of a node: number of the word -> value
        s.first_of = {}                                                 # step -> time of its first record at the controller

    act_words = staticmethod(lambda q: __import__("prep").act_words(q))
    act_packet = staticmethod(lambda c, v: __import__("prep").act_packet(c, v))

    # -------------------------------------------------------------------------------------------- the log
    def read(s):
        m, c = np.fromfile(s.dir / "mem.log", MEM), np.fromfile(s.dir / "sec.log", SEC)
        s.m, s.c = m, c
        hm = m["w"][:, 64].astype(np.uint64) | m["w"][:, 65].astype(np.uint64) << np.uint64(32)
        hc = c["w"][:, 18].astype(np.uint64) | c["w"][:, 19].astype(np.uint64) << np.uint64(32)
        s.place = (hm >> np.uint64(58)).astype(np.int64) | (m["w"][:, 66].astype(np.int64) & 15) << 6
        s.dig = [digest(m["w"][:, :64]), digest(c["w"][:, :18])]
        out = []
        for plane, (a, h) in enumerate(((m, hm), (c, hc))):
            g = lambda b, n: ((h >> np.uint64(b)) & np.uint64((1 << n) - 1)).astype(np.int64).tolist()
            out += list(zip(a["seq"].tolist(), a["t"].tolist(), [plane] * len(a), range(len(a)), a["node"].tolist(), a["out"].tolist(), g(0, 10), g(10, 17), g(27, 1), g(29, 25), g(54, 4), s.place.tolist() if plane == 0 else [0] * len(a), s.dig[plane].tolist()))
        out.sort()
        return out

    def run(s, idle=None):
        s.expect()
        log = s.read()
        z, targets = s.z, {}
        s.cnt = {n: [0] * 64 for n in s.nodes}
        s.flight, s.from_, s.order = defaultdict(list), defaultdict(set), {}
        s.open, s.fields, s.masks = {n: [] for n in s.nodes}, Counter(), {}
        s.busy, s.coll, s.queue, s.cho_out, s.ev_out = {}, {}, Counter(), Counter(), Counter()
        s.sent = {n: [] for n in s.nodes}                               # records that the controller has sent to this node
        s.table, s.step, s.setup_at, s.tokens, s.answers = 0, 0, 0, Counter(), []
        s.acts, s.chos = {n: [] for n in s.engs}, {n: [] for n in s.engs}
        s.words = Counter()
        into = [[s.in_mem, s.out_mem], [s.in_sec, s.out_sec]]
        for seq, t, plane, i, node, out, xm, ym, far, addr, kind, place, dig in log:
            s.now = t
            n = (node & 15, node >> 4)
            p = NS(i=i, plane=plane, n=n, xm=xm, ym=ym, far=far, addr=addr, kind=kind, place=place, dig=dig, t=t)
            key = plane, kind, addr, far, place, dig
            if not out:
                to = targets.get((xm, ym))
                if to is None: to = targets[xm, ym] = [(x, y) for x in range(10) if xm >> x & 1 for y in range(17) if ym >> y & 1]
                p.to = to
                none = [a for a in to if a not in s.nodes]
                if none or not to: s.bad("net", f"{n} sends plane {plane} kind {kind} to {none or 'nobody'}")
                s.flight[key].append([seq, n, set(to) - set(none)])
                s.from_[key].add(n)
            else:
                for f in s.flight.get(key, ()):
                    if n in f[2]:
                        f[2].discard(n)
                        p.src = f[1]
                        if len(s.from_[key]) == 1:                      # members of a group send the same packet: which is which cannot be seen
                            if s.order.get((plane, f[1], n), -1) > f[0]: s.bad("net", f"{n}: plane {plane} kind {kind} addr {addr:x} from {f[1]} has overtaken an older one")
                            s.order[plane, f[1], n] = max(f[0], s.order.get((plane, f[1], n), -1))
                        if not f[2]: s.flight[key].remove(f)
                        break
                else:
                    s.bad("net", f"{n}: plane {plane} kind {kind} addr {addr:x} that nobody has sent, or for the second time")
                    continue
                if not (xm >> n[0] & 1 and ym >> n[1] & 1): s.bad("net", f"{n}: the mask {xm:x} {ym:x} of a packet that came does not name this node")
            into[plane][out](p)
        s.finish()
        return s

    # -------------------------------------------------------------------------------------------- records
    def passed(s, n, c, v): return not c or U.signed16(s.cnt[n][c] - v) >= 0

    def ready(s, k): return all(s.passed(k.node, *w) for w in k.wait)

    def begin(s, k, what):
        """the first sign that a record runs"""
        if k.start is not None: return
        k.start = s.now
        if k.come is None: s.bad("start", f"{k.node}: record {k.no} of step {k.step} {what} before it has come")
        elif not s.ready(k):
            c, v = next(w for w in k.wait if not s.passed(k.node, *w))
            s.bad("start", f"{k.node}: record {k.no} of step {k.step} {what} although counter {c} is {s.cnt[k.node][c]} and it waits for {v}")

    def name(s, k): return f"record {k.no} of step {k.step} ({k.kind})"

    # -------------------------------------------------------------------------------------------- memory plane
    def in_mem(s, p):
        n = p.n
        if p.kind != HWR:                                               # answers leave ports only
            if s.nodes[n] != "port": s.bad("net", f"{n} sends kind {p.kind} on the memory plane")
            s.words["out", n] += 1
            return
        if s.nodes[n] not in ("tile", "vec") or len(p.to) != 1 or p.to[0] not in s.ports: return s.bad("write", f"{n} writes a word to {p.to}")
        port, w = p.to[0], p.addr
        h = s.tiles.get(n)
        good = p.place == 32 * h[0] + 8 * h[2] + h[1] if h else 64 + 4 * (n[0] - 1) <= p.place < 68 + 4 * (n[0] - 1)
        if not good: s.bad("place", f"{n}: a word for port {port} goes to place {p.place}, which is not one of this node")
        who = s.writer[n].get((port, w))
        k = who.popleft() if who else None
        if (port, p.place) in s.busy: s.bad("place", f"{n}: place {p.place} of port {port} is used for word {w:x} while word {s.busy[port, p.place][1]:x} is not stored yet")
        s.busy[port, p.place] = (k, w, n, None)
        if k is None: return s.bad("write", f"{n} writes word {w:x} of port {port}: in the reference this node does not, or not so often")
        s.begin(k, "writes")
        if k.stop is not None: s.bad("end", f"{n}: {s.name(k)} writes after its ADD")
        if p.dig != k.writes[port, w][0]: s.bad("write", f"{n}: {s.name(k)}, word {w:x} of port {port}: other bytes than in the reference")
        k.wrote += 1
        k.first_write = k.first_write or s.now

    def out_mem(s, p):
        n = p.n
        if p.kind == HWR:
            if n not in s.ports: return s.bad("net", f"{n} gets a word to write")
            d = s.m["w"][p.i, :64]
            return s.store(n, p.addr, [int(digest(d[16 * q:16 * q + 16], 16 * q)) for q in range(4)])
        if n in s.ports or s.nodes[n] in ("eng", "ctl"): return s.bad("net", f"{n} gets kind {p.kind} on the memory plane")
        for f in s.open[n]:
            if f.kind == p.kind and s.address(f) == p.addr and (s.nodes[n] != "tile" or p.src == f.port): break
        else:
            if p.kind == BLK and p.addr >> 14 & 1:                      # 6.4: a tile of the mask that has not asked drops the word
                if any(x >> n[0] & 1 and y >> n[1] & 1 for x, y in s.masks.get((p.src, p.addr), ())): s.words["dropped", n] += 1; return
                return s.bad("read", f"{n}: a weight word (addr {p.addr:x}) from {p.src} comes to a tile that is in no mask of its group")
            return s.bad("read", f"{n}: an answer (kind {p.kind}, addr {p.addr:x}) from {p.src} that nobody waits for")
        if p.src != f.port: s.bad("read", f"{n}: word {f.word + f.got:x} was asked from {f.port} and comes from {p.src}")
        s.words["in", n] += 1
        s.data(f, f.word + f.got, p.dig)
        if not f.got: s.fields[n, f.port] -= 1; f.first = s.now
        f.got += 1
        if f.got == f.words:
            s.open[n].remove(f)
            if f.k: f.k.answered += 1; f.k.last_answer = s.now

    @staticmethod
    def address(f):
        if f.kind != OPR: return f.place + f.got
        lay = f.place >> 15 & 3
        return f.place + 4 * f.got if lay == 2 else f.place + ((2 if lay == 1 else 4) * f.got << 7)

    def data(s, f, w, dig):
        """an answer against the memory and against the reference"""
        port = f.port
        if w >= len(s.valid[port]): return s.bad("read", f"{f.n}: word {w:x} lies behind the memory of port {port}")
        if not s.valid[port][w].any():                                  # an attention tile reads whole units of a list, also the entries that are not there yet; what it does with them the results show: rubbish stands there
            if f.k and f.k.kind == "tile_att" and s.valid[port][w & ~15:w | 15].any(): s.words["empty entries read", f.n] += 1
            else: return s.bad("read", f"{f.n}: word {w:x} of port {port} was never written")
        h = int(s.memory[port][w].sum(dtype=np.uint64))
        late = [t for t in s.changed[port].get(w, ()) if t >= f.t]
        if late: s.bad("read", f"{f.n}: word {w:x} of port {port} was written while {s.name(f.k) if f.k else 'somebody'} read it: the counters do not keep them apart")
        elif dig != h: s.bad("read", f"{f.n}: word {w:x} of port {port} comes with other bytes than those in the memory")
        if f.k and dig != f.k.reads.get((port, w)): s.bad("read", f"{f.n}: {s.name(f.k)}, word {w:x} of port {port}: other bytes than in the reference")

    def store(s, port, w, q4, q=None):
        if w >= len(s.valid[port]): return s.bad("write", f"word {w:x} lies behind the memory of port {port}")
        if q is None: s.memory[port][w] = q4; s.valid[port][w] = True
        else: s.memory[port][w, q] = q4; s.valid[port][w, q] = True
        s.changed[port].setdefault(w, []).append(s.now)
        s.words["store", port] += 1

    # -------------------------------------------------------------------------------------------- second plane
    def bits(s, p, b, n):
        w = s.c["w"][p.i]
        return int.from_bytes(w.tobytes(), "little") >> b & (1 << n) - 1

    def in_sec(s, p):
        n, k, a, kind = p.n, None, p.addr, s.nodes[p.n]
        if p.far: s.bad("net", f"{n} sends kind {p.kind} to the other die")
        if p.kind == REQ:
            x = int.from_bytes(s.c["w"][p.i].tobytes(), "little")
            ex = x >> 512
            rxm, rym, rkind, conv, members = ex & 0x3FF, ex >> 10 & 0x1FFFF, ex >> 27 & 3, ex >> 29 & 3, ex >> 31 & 127
            rows = [y for y in range(17) if p.ym >> y & 1]
            cols = [i for i in range(8) if x >> 64 * i + 63 & 1]
            if len(rows) != 1 or sum(2 << i for i in cols) != p.xm: return s.bad("read", f"{n}: a request with fields for columns {[i + 1 for i in cols]} goes to the mask {p.xm:x} {p.ym:x}")
            if not (rxm >> n[0] & 1 and rym >> n[1] & 1): s.bad("read", f"{n}: the answer to its request goes to the mask {rxm:x} {rym:x}, not to itself")
            if not members and rkind != 3 and (rxm != 1 << n[0] or rym != 1 << n[1]): s.bad("read", f"{n}: a request without a group is answered to the mask {rxm:x} {rym:x}")
            for i in cols:
                v = x >> 64 * i
                f = NS(n=n, port=(i + 1, rows[0]), word=v & 0x1FFFFFF, words=(v >> 25 & 15) + 1, place=v >> 29 & 0x1FFFF, gidx=v >> 46 & 0x7FFF, kind={0: BLK, 1: OPR, 2: VEC, 3: 9}[rkind], members=members, conv=conv, got=0, t=s.now, k=None, mask=(rxm, rym), quart={})
                if f.port not in s.ports: s.bad("read", f"{n} asks {f.port}, which is no port"); continue
                s.fields[n, f.port] += 1
                limit = {"tile": 6, "vec": 12}.get(kind, 32)
                if s.fields[n, f.port] > limit: s.bad("place", f"{n}: {s.fields[n, f.port]} open requests at port {f.port}, only {limit} are allowed")
                if f.word % 16 + f.words > 16: s.bad("read", f"{n}: a field goes over the end of a block: word {f.word:x}, {f.words} words")
                s.open[n].append(f)
                if members and f.kind == BLK:                           # the last two masks of every address
                    for j in range(f.words):
                        m = s.masks.setdefault((f.port, f.place + j), [])
                        if f.mask not in m: m[:] = [*m[-1:], f.mask]
                if kind in ("tile", "vec"): s.reads(f)
                elif kind == "eng": s.bad("read", f"{n} asks for words over the network")
        elif p.kind == ADD: s.add(p)
        elif p.kind == ACK: s.ack_in(p)
        elif p.kind == REC:
            if n == s.ctl: s.record(p)
            else: s.event(p)
        elif p.kind == HWQ: s.quarter_in(p)
        elif p.kind == REG:
            if n == s.ctl: s.register(p)
        elif p.kind == ACT:
            w = int.from_bytes(s.c["w"][p.i, :18].tobytes(), "little")
            k = next((k for k in s.running(n) if k.act.get((a & 0x1FFFF, w), 0)), None)
            if k is None: return s.bad("write", f"{n} sends activations for word {a:x} that no running record has in the reference")
            s.begin(k, "sends activations")
            k.act[a & 0x1FFFF, w] -= 1
        elif p.kind == CHO:
            x = int.from_bytes(s.c["w"][p.i, :16].tobytes(), "little")
            c = [x >> 64 * i & (1 << 64) - 1 for i in range(8)]
            while len(c) > 1 and not c[-1]: c.pop()
            k = next((k for k in s.running(n) if k.cho.get(tuple(c), 0)), None)
            for e in p.to: s.cho_out[n, e] += 1
            if any(s.cho_out[n, e] > 4 for e in p.to): s.bad("place", f"{n}: more than 4 packets of choices at an engine")
            if k is None: return s.bad("write", f"{n} sends choices that no running record has in the reference: " + " ".join(f"{v:x}" for v in c[:2]))
            s.begin(k, "sends choices")
            k.cho[tuple(c)] -= 1
        elif p.kind == HRD:
            if n not in s.ports: s.bad("net", f"{n} answers a read of the memory")
        else: s.bad("net", f"{n} sends kind {p.kind} on the second plane")

    def running(s, n): return [k for k in s.recs[n] if k.come is not None and k.stop is None]

    def reads(s, f):
        n = f.n
        for i in range(f.words):
            a = f.port, f.word + i
            who = [k for k in s.reader[n].get(a, ()) if k.come is not None and k.stop is None]
            if not who:
                s.bad("read", f"{n} asks for word {a[1]:x} of port {a[0]}: no record that runs here reads it" + ("" if s.reader[n].get(a) else ", none at all does"))
                break
            k = next((k for k in who if a not in k.seen and s.ready(k)), None) or next((k for k in who if a not in k.seen), who[0])
            if f.k is None: f.k = k; k.fields += 1
            elif f.k is not k and a in f.k.reads: k = f.k
            k.seen.add(a)
            k.words += 1
        if f.k: s.begin(f.k, "asks for words")

    def add(s, p):
        n = p.n
        sig = p.xm, p.ym, p.far, p.addr >> 8 & 63, p.addr & 255
        who = [k for k in s.recs[n] if k.come is not None and sig in k.add]
        if not who:
            if s.nodes[n] == "port": return s.bad("end", f"port {n} reports an error: counter {sig[3]}, value {sig[4]}")
            return s.bad("end", f"{n} adds {sig[4]} to counter {sig[3]} of the nodes {p.xm:x} {p.ym:x}: no record that has come here does")
        done = lambda k: k.acked == len(k.writes) + len(k.quart) and not sum(k.act.values()) and not sum(k.cho.values()) and not sum(k.event.values()) and s.ready(k) and not any(f.k is k for f in s.open[n]) and (not k.reads or k.seen or not k.writes)
        k = next((k for k in who if done(k)), None)
        if k is None:
            k = who[0]
            why = f"{len(k.writes) + len(k.quart) - k.acked} of {len(k.writes) + len(k.quart)} words are not acknowledged" if k.acked < len(k.writes) + len(k.quart) else "its counters do not allow it" if not s.ready(k) else "not everything has left it"
            s.bad("end", f"{n}: {s.name(k)} sends its ADD too early: {why}")
        k.add.remove(sig)
        if not k.add: k.stop = s.now; k.start = k.start if k.start is not None else s.now

    def record(s, p):
        """a record leaves the controller: the next packet of the set-up or the next entry"""
        x = int.from_bytes(s.c["w"][p.i, :16].tobytes(), "little")
        for t in p.to:
            s.queue[t, p.addr & 7] += 1
            room = s.z.queues.get(s.nodes.get(t), [0, 0, 0])
            if (p.addr & 7) >= len(room) or s.queue[t, p.addr & 7] > room[p.addr & 7]: s.bad("place", f"a record for queue {p.addr & 7} of {t} has no place there")
        if s.table == 0 and s.setup_at < len(s.setup):
            return s.raw(p, x)
        no, step = s.table % len(s.ref.entries), s.table // len(s.ref.entries)
        s.table += 1
        if step >= s.ref.steps: return s.bad("table", "a record behind the last step")
        s.first_of.setdefault(step, s.now)
        e = s.ref.entries[no]
        if (p.xm, p.ym, p.addr & 7) != (e["xm"], e["ym"], e["queue"]): s.bad("table", f"record {no} of step {step} goes to {p.xm:x} {p.ym:x} queue {p.addr & 7} instead of {e['xm']:x} {e['ym']:x} queue {e['queue']}")
        f = U.pack_record(e["kind"], U.at_step(e, step))
        if x != f:
            i = next(i for i in range(16) if (x ^ f) >> 32 * i & 0xFFFFFFFF)
            s.bad("table", f"record {no} of step {step}: word {i} is {x >> 32 * i & 0xFFFFFFFF:08x} instead of {f >> 32 * i & 0xFFFFFFFF:08x}")

    def raw(s, p, x):
        ex = int.from_bytes(s.c["w"][p.i, 16:18].tobytes(), "little")
        got = p.xm, p.ym, p.kind, p.addr, ex, x
        if s.setup_at >= len(s.setup): return False
        want = s.setup[s.setup_at]
        if got != want: s.bad("table", f"packet {s.setup_at} of the set-up is not that of the table: kind {got[2]} addr {got[3]:x} to {got[0]:x} {got[1]:x} instead of kind {want[2]} addr {want[3]:x} to {want[0]:x} {want[1]:x}")
        s.setup_at += 1
        return True

    def register(s, p):
        """the program also clears its counters, asks nodes and writes request tables: only the list of the table is compared word by word"""
        ex = int.from_bytes(s.c["w"][p.i, 16:18].tobytes(), "little")
        x = int.from_bytes(s.c["w"][p.i, :16].tobytes(), "little")
        if s.setup_at < len(s.setup) and s.table == 0 and (p.xm, p.ym, p.kind, p.addr, ex, x) == s.setup[s.setup_at]: s.setup_at += 1
        elif s.setup_at < len(s.setup) and s.setup_at and s.table == 0: s.raw(p, x)

    def event(s, p):
        n, w = p.n, s.c["w"][p.i, :16].tobytes()
        if p.to != [s.ctl]: return s.bad("net", f"{n} sends an event to {p.to}")
        s.ev_out[n] += 1
        if s.ev_out[n] > 4: s.bad("place", f"{n}: more than 4 events at the controller")
        if w[0] & 15 != 2: return s.bad("token", f"{n} reports: event of type {w[0] & 15}: " + " ".join(f"{int.from_bytes(w[4 * i:4 * i + 4], 'little'):08x}" for i in range(4)))
        k = next((k for k in s.running(n) if k.event.get(w, 0)), None)
        if k is None: return s.bad("token", f"{n}: tokens that the reference does not have: " + " ".join(f"{int.from_bytes(w[4 * i:4 * i + 4], 'little'):08x}" for i in range(6)))
        s.begin(k, "sends tokens")
        k.event[w] -= 1
        s.tokens["right"] += sum(w[4 * i:4 * i + 4] != b"\xff\xff\xff\xff" for i in range(3, 16))

    def quarter_in(s, p):
        n, ex = p.n, int.from_bytes(s.c["w"][p.i, 16:18].tobytes(), "little")
        q, c, one, x, y, cp = ex & 3, ex >> 2 & 7, ex >> 5 & 1, ex >> 6 & 15, ex >> 10 & 31, ex >> 16 & 15
        if len(p.to) != 1 or p.to[0] not in s.ports: return s.bad("write", f"{n} writes 64 bytes to {p.to}")
        port, w = p.to[0], p.addr
        if (x, y) != n: s.bad("place", f"{n} writes 64 bytes in the name of {(x, y)}")
        want = s.engs.get(n, 4)
        if c != want: s.bad("place", f"{n} uses collector {c} instead of {want}")
        u = s.coll.get((n, port, cp))
        if u is None or u.done: u = s.coll[n, port, cp] = NS(word=w, q=0, k=[], done=False, one=one)
        elif u.word != w or one: s.bad("place", f"{n}: word {cp} of the collector at {port} is used for word {w:x} while word {u.word:x} is in it"); u.word = w
        if u.q >> q & 1: s.bad("place", f"{n}: quarter {q} of word {w:x} comes twice")
        u.q |= 1 << q
        if n == s.ctl: return                                           # what the program itself writes is compared at the end
        who = s.writer[n].get((port, w, q))
        k = who.popleft() if who else None
        if k is None: return s.bad("write", f"{n} writes quarter {q} of word {w:x} of port {port}: in the reference this node does not, or not so often")
        u.k.append(k)
        s.begin(k, "writes")
        if k.stop is not None: s.bad("end", f"{n}: {s.name(k)} writes after its ADD")
        if int(digest(s.c["w"][p.i, :16], 16 * q)) != k.quart[port, w, q]: s.bad("write", f"{n}: {s.name(k)}, quarter {q} of word {w:x} of port {port}: other bytes than in the reference")
        k.wrote += 1

    def ack_in(s, p):
        a = p.addr
        what, x, y = a >> 8 & 3, a >> 15 & 15, a >> 10 & 31
        if (x, y) != p.n: s.bad("place", f"{p.n} gives a place back in the name of {(x, y)}")
        if len(p.to) != 1: s.bad("place", f"{p.n} gives a place back to {len(p.to)} nodes")
        if s.nodes[p.n] == "tile" and what == 2:                        # D4 and D14: in the order of the records, when they have ended
            k = next((k for k in s.recs[p.n] if k.come is not None and k.back is None), None)
            if k is None: return s.bad("place", f"{p.n} gives back a place of its queue without a record")
            k.back = s.now
            if k.stop is None and k.add: s.bad("place", f"{p.n} gives back the place of {s.name(k)} before it has ended")

    def out_sec(s, p):
        n, a, kind = p.n, p.addr, s.nodes[p.n]
        if p.kind == ADD:
            c = a >> 8 & 63
            s.cnt[n][c] = s.cnt[n][c] + (a & 255) & 0xFFFF
        elif p.kind == REG:
            if (a >> 18 & 3) == 1 and (a & 0x3FFFF) < 64 and kind != "port": s.cnt[n][a & 63] = int(s.c["w"][p.i, 0]) & 0xFFFF
            if (a >> 18 & 3) == 1 and 0x100 <= (a & 0x3FFFF) < 0x300 and kind in ("tile", "vec"): s.have[n][(a & 0x3FFFF) - 0x100] = int(s.c["w"][p.i, 0])
        elif p.kind == REC and n != s.ctl:
            if (a & 7) == 2: return
            k = next((k for k in s.recs[n] if k.come is None), None)
            if k is None: return s.bad("table", f"{n} gets a record too many")
            k.come = s.now
            if s.nodes[n] in ("tile", "vec") and k is next(r for r in s.recs[n] if r.step == k.step):          # the first of a step: the request table has to stand
                wrong = [(i, s.have[n].get(i), v) for i, v in s.table_of[k.step].items() if s.have[n].get(i) != v]
                if wrong: s.bad("table", f"{n}: {len(wrong)} words of the request table are wrong in step {k.step}, the first one: request {wrong[0][0] % 256 // 4} word {wrong[0][0] & 3} is {wrong[0][1]} instead of {wrong[0][2]}")
            if k.rec != s.c["w"][p.i, :16].tobytes(): s.bad("table", f"{n} gets another record than {s.name(k)}")
        elif p.kind == ACK: s.ack_out(p)
        elif p.kind == HWQ:
            ex = int.from_bytes(s.c["w"][p.i, 16:18].tobytes(), "little")
            q = ex & 3
            u = s.coll.get((p.src, n, ex >> 16 & 15))
            if u: u.there = getattr(u, "there", 0) | 1 << q
            s.store(n, a, int(digest(s.c["w"][p.i, :16], 16 * q)), q)
        elif p.kind == HRD: s.hrd(p)

    def ack_out(s, p):
        n, a = p.n, p.addr
        what, pl, x, y, qu = a >> 8 & 3, a & 255, a >> 15 & 15, a >> 10 & 31, a >> 19 & 7
        if what == 0 and s.nodes[n] in ("tile", "vec"):
            u = s.busy.pop(((x, y), pl), None)
            if u is None: return s.bad("place", f"{n}: place {pl} of port {(x, y)} comes back, but it was free")
            if u[2] != n: return s.bad("place", f"{n}: place {pl} of port {(x, y)} comes back here, but {u[2]} has used it")
            if u[0]: u[0].acked += 1
        elif what == 0:
            u = s.coll.get((n, (x, y), pl))
            if u is None or u.done: return s.bad("place", f"{n}: word {pl} of the collector at {(x, y)} comes back, but it was free")
            if not u.one and getattr(u, "there", 0) != 15: s.bad("place", f"{n}: word {pl} of the collector at {(x, y)} comes back with quarters {getattr(u, 'there', 0):x}")
            u.done = True
            for k in u.k: k.acked += 1
        elif what == 2 and n == s.ctl:
            if s.queue[(x, y), qu] <= 0: return s.bad("place", f"queue {qu} of {(x, y)} gives back a place that was free")
            s.queue[(x, y), qu] -= 1
        elif what == 2 and qu == 3:
            if s.cho_out[n, (x, y)] <= 0: return s.bad("place", f"{n}: the engine {(x, y)} gives back a place for choices that was free")
            s.cho_out[n, (x, y)] -= 1
        elif what == 2 and (x, y) == s.ctl:
            if s.ev_out[n] <= 0: return s.bad("place", f"{n}: the controller gives back a place for events that was free")
            s.ev_out[n] -= 1
        else: s.bad("place", f"{n}: an acknowledgement {a:x} for nothing")

    def hrd(s, p):
        """answer to the controller: four quarters per word"""
        q, w, tag = p.addr & 3, p.addr >> 2 & 15, p.addr >> 6 & 255
        for f in s.open[p.n]:
            if f.kind == 9 and f.place >> 6 & 255 == tag and f.port == p.src and 0 <= w - (f.place >> 2 & 15) < f.words: break
        else: return s.bad("read", f"{p.n}: an answer for tag {tag} word {w} that it does not wait for")
        i = f.word + w - (f.place >> 2 & 15)
        if (i, q) in f.quart: s.bad("read", f"{p.n}: quarter {q} of word {i:x} comes twice")
        if not f.quart: s.fields[p.n, f.port] -= 1
        f.quart[i, q] = 1
        if not s.valid[f.port][i, q]: s.words["never written, read by the controller", p.n] += 1
        elif int(digest(s.c["w"][p.i, :16], 16 * q)) != int(s.memory[f.port][i, q]) and not [t for t in s.changed[f.port].get(i, ()) if t >= f.t]: s.bad("read", f"{p.n}: quarter {q} of word {i:x} of port {f.port} comes with other bytes than those in the memory")
        if len(f.quart) == 4 * f.words: s.open[p.n].remove(f)

    # -------------------------------------------------------------------------------------------- the end
    def finish(s):
        lost = [(f[1], k[0], k[1], k[2], sorted(f[2])) for k, v in s.flight.items() for f in v if f[2]]
        for src, plane, kind, addr, to in lost: s.bad("net", f"plane {plane} kind {kind} addr {addr:x} from {src} never came to {to}")
        for (port, pl), u in s.busy.items(): s.bad("place", f"{u[2]}: place {pl} of port {port} never came back")
        for (n, port, cp), u in s.coll.items():
            if not u.done: s.bad("place", f"{n}: word {cp} of the collector at {port} never came back")
        for (t, q), v in s.queue.items():
            if v: s.bad("place", f"queue {q} of {t}: {v} places never came back")
        for (n, e), v in s.cho_out.items():
            if v: s.bad("place", f"{n}: {v} places for choices at {e} never came back")
        for n, v in s.ev_out.items():
            if v: s.bad("place", f"{n}: {v} places for events at the controller never came back")
        for n in s.recs:
            for f in s.open[n]: s.bad("read", f"{n}: word {f.word + f.got:x} of port {f.port} was asked for and never came")
            for k in s.recs[n]:
                if k.stop is None and k.add: s.bad("end", f"{n}: {s.name(k)} has not ended" + ("" if k.come is not None else ", it has never come"))
                miss = len(k.writes) + len(k.quart) - k.wrote
                if miss: s.bad("write", f"{n}: {s.name(k)}: {miss} of {len(k.writes) + len(k.quart)} words are missing")
                for what, c in (("activations", k.act), ("choices", k.cho)):
                    if sum(c.values()): s.bad("write", f"{n}: {s.name(k)}: {sum(c.values())} packets of {what} are missing")
                if sum(k.event.values()): s.bad("token", f"{n}: {s.name(k)}: {sum(k.event.values())} packets of tokens are missing")
                if k.come is not None and s.nodes[n] == "tile" and k.reads and set(k.reads) - k.seen: s.bad("read", f"{n}: {s.name(k)}: {len(set(k.reads) - k.seen)} of {len(k.reads)} words were never asked for")
        if s.table != s.ref.steps * len(s.ref.entries): s.bad("table", f"{s.table} records were sent instead of {s.ref.steps} x {len(s.ref.entries)}")
        if s.setup_at != len(s.setup): s.bad("table", f"{s.setup_at} of {len(s.setup)} packets of the set-up were sent")
        s.final()

    def why(s, k):
        """what an unfinished record waits for"""
        n = k.node
        if k.come is None: return "it has never come"
        for c, v in k.wait:
            if not s.passed(n, c, v):
                owe = [f"record {j.no} of step {j.step} at {j.node}" for r in s.recs.values() for j in r for a in j.add if a[3] == c and a[0] >> n[0] & 1 and a[1] >> n[1] & 1 and (j.step, j.no) <= (k.step, k.no)]
                return f"it waits for counter {c}: {s.cnt[n][c]} of {v}" + (f", owed by {', '.join(owe[:4])}{' and others' if len(owe) > 4 else ''}" if owe else ", nobody owes anything")
        open_ = [f for f in s.open[n] if f.k is k]
        out = [f"word {f.word + f.got:x} of port {f.port}, asked at {f.t / 1e6:.3f} us" for f in open_]
        if out: return f"{len(out)} requests are not answered: {'; '.join(out[:3])}"
        if set(k.reads) - k.seen and s.nodes[n] != "eng": return f"it has asked for {len(k.seen)} of {len(k.reads)} words" + ("" if k.start is not None else ", it has not begun")
        if k.wrote < len(k.writes) + len(k.quart): return f"it has written {k.wrote} of {len(k.writes) + len(k.quart)} words" + ("" if k.start is not None else ", it has not begun")
        if k.acked < k.wrote: return f"{k.wrote - k.acked} of its words are not acknowledged"
        rest = {"activations": sum(k.act.values()), "choices": sum(k.cho.values()), "tokens": sum(k.event.values())}
        return "; ".join(f"{v} packets of {w} are missing" for w, v in rest.items() if v) or "all is done, only its ADD is missing"

    def stopped(s):
        """for a run that did not end: the oldest unfinished record of every node and what it waits for; the first one that waits for no other record"""
        out = []
        for n in s.recs:
            k = next((k for k in s.recs[n] if k.stop is None and k.add), None)
            if k: out.append((k.step, k.no, f"{n}: {s.name(k)}: {s.why(k)}"))
        return [t for *_, t in sorted(out)]

    def measure(s):
        """times and loads, ns and bytes: what the log shows"""
        us = lambda t: round(t / 1e6, 3)
        ks = [k for r in s.recs.values() for k in r if k.stop is not None]
        if not ks: return {}
        out = {"steps_us": [], "layers_us": [], "record_us": {}, "gap_ns": []}
        for st in range(s.ref.steps):
            r = [k for k in ks if k.step == st]
            if not r: continue
            out["steps_us"].append(us(max(k.stop for k in r) - s.first_of.get(st, min(k.come for k in r))))
            last = s.first_of.get(st, 0)
            for l in sorted({s.ref.entries[k.no]["layer"] for k in r if s.ref.entries[k.no].get("layer") is not None}):
                e = max(k.stop for k in r if s.ref.entries[k.no]["layer"] == l)
                out["layers_us"].append((st, l, us(e - last)))
                last = e
        kinds = defaultdict(list)
        for k in ks: kinds[k.kind].append((k.stop - k.start) / 1e6)
        out["record_us"] = {a: (len(v), round(sum(v) / len(v), 3), round(max(v), 3)) for a, v in kinds.items()}
        t0, t1 = min(k.come for k in ks), max(k.stop for k in ks)
        ns = (t1 - t0) / 1000
        w = Counter()
        for a, plane in ((s.m, 0), (s.c, 1)):
            for o in (0, 1):
                node, cnt = np.unique(a["node"][(a["out"] == o) & (a["t"] >= t0) & (a["t"] <= t1)], return_counts=True)
                for n, c in zip(node.tolist(), cnt.tolist()): w[f"{'mem' if not plane else 'sec'} {'out of' if o else 'into'} the network ({n & 15},{n >> 4})"] = round(c / ns, 4)
        out["words_per_cycle"] = dict(w)
        t = s.c["t"][(s.c["node"] == (s.ctl[0] | s.ctl[1] << 4)) & (s.c["out"] == 0) & ((s.c["w"][:, 19] >> 22 & 15) == REC)].astype(np.int64)
        g = np.diff(np.sort(t)) / 1000
        out["gap_ns"] = [round(float(v), 1) for v in np.percentile(g, [0, 50, 90, 100])] if len(g) else []
        return out

    def final(s):
        """the memory at the end: what the simulator has left, word by word"""
        s.compared = 0
        for n, p in s.ports.items():
            f = s.dir / f"end{p}.bin"
            if not f.exists(): s.bad("memory", f"port {n}: no memory at the end"); continue
            got, want = np.fromfile(f, np.uint8), s.ref.last[p]
            if len(got) < len(want): s.bad("memory", f"port {n}: only {len(got)} bytes"); continue
            diff = np.flatnonzero((got[:len(want)].reshape(-1, 256) != want.reshape(-1, 256)).any(1))
            diff = [int(w) for w in diff if w >= s.ref.border * 16 or s.valid[n][w].any()]
            s.compared += len(want) // 256
            for w in diff[:s.limit]: s.bad("memory", f"port {n}: word {w:x} at the end is not that of the reference")
            s.count["memory"] += max(0, len(diff) - s.limit)

    def report(s, quiet=False):
        n = sum(s.count.values())
        if not quiet:
            for e in s.errors: print(e)
        ends = [k.stop for r in s.recs.values() for k in r if k.stop is not None]
        print(f"{'GOOD' if not n else 'WRONG'}: {n} errors {dict(s.count) if n else ''}; {sum(len(r) for r in s.recs.values())} records on nodes, {len(s.m) + len(s.c)} packets at the sockets, {sum(len(k.writes) for r in s.recs.values() for k in r)} words and "
              f"{sum(len(k.quart) for r in s.recs.values() for k in r)} quarters written, {s.tokens['right']} tokens, {s.compared} words of memory compared, last ADD at {max(ends, default=0) / 1e6:.3f} us")
        return n


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("folder")
    a.add_argument("--quiet", action="store_true")
    a.add_argument("--measure", action="store_true")
    a = a.parse_args()
    c = Check(a.folder).run()
    n = c.report(a.quiet)
    for t in c.stopped()[:12]: print("  waits  " + t)
    if a.measure:
        for k, v in c.measure().items(): print(f"  {k}: {v}")
    sys.exit(bool(n))
