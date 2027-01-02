"""Everything around one attention tile: controller, 32 memory ports, the other tiles of a group read, the network. One call per clock cycle, no simulator in here.

The tile is seen only through its two sockets (soc.md, 5): words it sends are looked at one by one and compared with tile_ref.py, words for it are made here. The rules are from soc.md 5.3, 5.5, 6.2, 6.4 and 8.
A fault raises Fault with the reason. What may differ in time does: answers of different fields in any order, the words of one field count up; the last member of a group asks when it likes; ACKs in any order."""
import heapq
import os
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

import tile_ref as T

R = T.R
_pos = lambda fs: {n: (b, (1 << w) - 1) for n, b, w, _ in fs}
HDR, ADDR, EXTRA = _pos(R.HEADER), {k: _pos(f) for k, f in R.ADDR.items()}, {k: _pos(f) for k, f in R.EXTRA.items()}
REQF, REQTAB = _pos(R.FIELD64["REQ field, one per port column"]), _pos(R.REQTAB)
MEM_NAME, SEC_NAME = {v: k for k, v in R.MEM.items()}, {v: k for k, v in R.SEC.items()}
TRACE = "TRACE" in os.environ
SEC_D, SEC_X, MEM_D = 512, 64, 2048                                     # bits of data and of the extra field


class Fault(AssertionError):
    pass


def need(ok, *what):
    if not ok:
        raise Fault(*what)


def get(v, fs, n):
    b, m = fs[n]
    return v >> b & m


def put(fs, **k):
    x = 0
    for n, v in k.items():
        b, m = fs[n]
        assert 0 <= v <= m, (n, v, m)
        x |= v << b
    return x


def head(kind, sec, xm, ym, addr=0, far=0, place=0):
    h = put(HDR, xm=xm, ym=ym, far=far, addr=addr, kind=(R.SEC if sec else R.MEM)[kind])
    return h if sec else h | put(HDR, place=place)


def sec(kind, xm, ym, addr=0, extra=0, data=0, far=0): return (head(kind, 1, xm, ym, addr, far) << SEC_X | extra) << SEC_D | data


def bits(v): return [i for i in range(v.bit_length()) if v >> i & 1]


def one(v): return v and not v & (v - 1)


def signed16(v): return T.signed(v & 0xFFFF, 16)


@dataclass
class Entry:
    """A record on its way: what it needs, what it has asked for, what it has stored."""
    rec: T.Rec
    job: T.Job
    want: dict                                                          # (die, half, port, word) -> (bytes, who)
    n: int = 0
    gate: object = 0                                                    # when the last ADD for its wait goes out: cycle after it became the next one, or ("end", number of an earlier record, cycles later)
    here: bool = False                                                  # it has arrived
    asked: set = field(default_factory=set)
    came: int = 0                                                       # words that have arrived
    written: set = field(default_factory=set)
    acks: int = 0                                                       # stored words whose ACK has arrived at the tile
    adds: set = field(default_factory=set)                              # dies that have got the ADD
    ended: int = -1
    first: int = -1                                                     # cycle of the first request
    before: list = field(default_factory=list)                          # register writes that go out before this record, when all others have ended
    strange: int = 0                                                    # words that nobody here asked for and that are still on their way


@dataclass
class Field:                                                            # one field of a REQ packet, on its way
    key: tuple                                                          # half, port
    word: int
    n: int
    kind: str
    place: int
    entry: Entry
    group: bool
    gidx: int = 0
    first: bool = True


class World:
    def __init__(w, z, me, mem, entries, table, seed=1, lat=(20, 60), form="spread", ack=(20, 200), others=(-50, 50), stall=(0.0, 1), sstall=(0.0, 1), gap=0.0, unasked=True, strict=True, extra_regs=0, answer=None, cnt=None, order=False):
        w.z, w.me, w.mem, w.table = z, me, mem, table
        w.g = np.random.default_rng([seed, 5])
        w.entries = entries
        for n, e in enumerate(entries):
            e.n = n
        w.lat, w.form, w.ack, w.others, w.stall, w.sstall, w.gap, w.unasked, w.strict = lat, form, ack, others, stall, sstall, gap, unasked, strict
        w.answer = answer                                               # another function for the time of the answers (rates)
        w.now = 0
        w.xy = me.xy(z)
        w.node = {T.port_node(z, h, p): (h, p) for h in range(z.halves) for p in range(1 << z.port_lg)}
        w.mo, w.so = [], []                                             # heaps: (cycle, number, word)
        w.no = w.ctl_at = 0
        w.cnt = list(cnt) if cnt else [0] * 64                          # the counters of the tile as they must stand
        w.open = {}                                                     # (half, port) -> fields whose first word has not come
        w.places = {}                                                   # (die or "far", port, place) -> entry: words on their way
        w.group_log = {}
        w.groups = {}                                                   # (half, port, gidx) -> field that is open
        w.sent = w.taken = w.done = 0                                   # records sent, ACKs with what = 2, records ended
        w.reads = []                                                    # open reads of registers: (tag, function that looks at the answer)
        w.log = []
        w.stat = dict(req=0, fields=0, words=0, opr=0, blk=0, hwr=0, add=0, ack=0, unasked=0, mo=0, wait_mo=0, entry_req=0, entry_fields=0)
        w.reg_script = []
        w.tick = None                                                   # called in every cycle: for tests of the registers
        w.more_adds = []                                                # ADDs that no record sends: (counter, value, xm, ym, far)
        w.held = False                                                  # the tile must not start a record now
        w.order, w.kept = order, []                                     # order: the worst that the other tiles of a group may do (see `late`)
        w.group_time = {}
        w.ready = [True, True]
        w._stop = [0, 0]
        w.last = 0                                                      # cycle of the last event, to see when everything stands still
        w.recs_at = 0                                                   # not before this cycle the next record
        w.regs = {}
        w.quiet = 3000 + 4 * max(lat[1], ack[1], abs(others[1])) + (max(e.gate if isinstance(e.gate, int) else e.gate[2] for e in entries) if entries else 0)
        for h in range(z.halves):
            for rho in range(64):
                w.reg_table(h, rho, w.table[rho] if h == me.half else T.Request(base=(rho * 7919 + 13) & 0xFFFFFF, len=rho * 3 + 1, live=1, cap=5))      # the other half gets other numbers: a tile that mixes them up shows
        w.reg_script += [(4 * c, v) for c, v in enumerate(w.cnt) if v] + [(0, 77)]        # start values of the counters; counter 0 stays 0 whatever is written
        w.g.shuffle(w.reg_script)
        for a in w.reg_script:
            w._ctl(0, w.reg_write(*a))
        w.plan_waits()

    # -------------------------------------------------------------------------------------------------------------------- words for the tile
    def _so(w, delay, v, act=None):
        w.no += 1
        heapq.heappush(w.so, (w.now + int(delay), w.no, v, act))

    def _ctl(w, delay, v, act=None):
        """a word of the controller: two words of one sender to one target keep their order (5.4)"""
        w.ctl_at = max(w.ctl_at, w.now + int(delay))
        w._so(w.ctl_at - w.now, v, act)

    def _mo(w, at, v, act=None):
        w.no += 1
        heapq.heappush(w.mo, (int(at), w.no, v, act))

    def to_me(w, kind, addr=0, extra=0, data=0): return sec(kind, 1 << w.xy[0], 1 << w.xy[1], addr, extra, data)

    def reg_write(w, offset, value, strobe=15):
        x, y = w.z.ctl
        return w.to_me("REG", put(ADDR["REG"], offset=offset >> 2, op=1, tag=int(w.g.integers(32))), put(EXTRA["REG"], x=x, y=y, strobe=strobe), value)

    def reg_table(w, h, rho, q):
        """an entry of the table of requests: 16 bytes at 0x400 + 0x400 h + 16 rho"""
        v = put(REQTAB, **{n: getattr(q, n) for n in REQTAB})
        for i in range(4):
            w.reg_script.append((R.REGS["REQTAB"] + (R.REGS["REQTAB1"] - R.REGS["REQTAB"]) * h + 16 * rho + 4 * i, v >> 32 * i & 0xFFFFFFFF))

    def reg_read(w, offset, look, delay=0):
        x, y = w.z.ctl
        tag = int(w.g.integers(32))
        w.reads.append((tag, offset, look))
        w._ctl(delay, w.to_me("REG", put(ADDR["REG"], offset=offset >> 2, op=0, tag=tag), put(EXTRA["REG"], x=x, y=y, strobe=15)))

    def add(w, delay, counter, value):
        def act():
            if counter:
                w.cnt[counter] = w.cnt[counter] + value & 0xFFFF
        w._so(delay, w.to_me("ADD", put(ADDR["ADD"], value=value, counter=counter)), act)

    # ------------------------------------------------------------------------------------------------------------------------------- waits
    def plan_waits(w):
        """For every record what has to be added to its counter so that it may start, given what the records before it have got."""
        w.due = list(w.cnt)
        w.todo = {}
        for e in w.entries:
            c, v = e.rec["wait_cnt"], e.rec["wait_val"]
            miss = signed16(v - w.due[c])
            if c == 0:
                need(miss <= 0, "bench: a record that waits for counter 0 never starts", v)
                miss = 0
            w.todo[e.n] = max(0, miss)
            w.due[c] = w.due[c] + max(0, miss) & 0xFFFF
            r, (x, y) = e.rec, w.xy
            if r["add_far"] != 1 and r["add_cnt"] and r["add_xm"] >> x & 1 and r["add_ym"] >> y & 1:        # this record adds to a counter of the tile itself
                w.due[r["add_cnt"]] = w.due[r["add_cnt"]] + r["add_val"] & 0xFFFF

    def open_gate(w, e, delay):
        """the ADDs that this record waits for, in pieces"""
        miss = w.todo.pop(e.n, 0)
        while miss:
            v = min(miss, int(w.g.integers(1, 256)))
            miss -= v
            w.add(delay + int(w.g.integers(0, 20)) if miss else delay + 20, e.rec["wait_cnt"], v)

    def over(w, e): return e.ended >= 0 or w.may_run(e) and e.acks == len(e.want)           # everything stored; its ADD may still be on the way out

    def may_run(w, e): return e.here and (not w.held or e.first >= 0) and signed16(w.cnt[e.rec["wait_cnt"]] - e.rec["wait_val"]) >= 0

    # ---------------------------------------------------------------------------------------------------------------- what the tile has sent
    def on_req(w, v):
        h, x = v >> SEC_D + SEC_X, v >> SEC_D & (1 << SEC_X) - 1
        xm, ym = get(h, HDR, "xm"), get(h, HDR, "ym")
        need(not get(h, HDR, "far"), "a request for the memory of the other die")
        need(one(ym), "a request packet goes to one row of ports", ym)
        y = bits(ym)[0]
        fields = [(i + 1, v >> 64 * i & (1 << 64) - 1) for i in range(8)]
        fields = [(c, f) for c, f in fields if get(f, REQF, "valid")]
        need(fields, "a request packet without a field")
        need(xm == sum(1 << c for c, _ in fields), "columns of the packet and valid fields differ", bin(xm), [c for c, _ in fields])
        rkind, conv, members, rfar = (get(x, EXTRA["REQ"], n) for n in ("rkind", "conv", "members", "rfar"))
        to = get(x, EXTRA["REQ"], "rxm"), get(x, EXTRA["REQ"], "rym")
        need(rkind in (0, 1) and not conv and not rfar, "request with a wrong kind, conversion or die", rkind, conv, rfar)
        w.stat["req"] += 1
        w.kinds = set()
        for c, f in fields:
            need((c, y) in w.node, "no port there", c, y)
            half, port = w.node[c, y]
            word, n, place, gidx = get(f, REQF, "word"), get(f, REQF, "words") + 1, get(f, REQF, "place"), get(f, REQF, "gidx")
            need((word & 15) + n <= 16, "a field goes beyond its block", hex(word), n)
            w.on_field(half, port, word, n, "BLK" if rkind == 0 else "OPR", place, members, gidx, to)
        if w.kinds == {"entry"}:
            w.stat["entry_req"] += 1
            w.stat["entry_fields"] += len(fields)

    def owner(w, half, port, word, n, kind, members, place):
        """The record that this field belongs to: the oldest one that needs these words and has not asked for them."""
        why = "nobody needs this word"
        for e in w.entries[w.done_all:]:
            if not e.here:
                break
            if e.ended >= 0 or e.job.idle:
                continue
            got = [e.job.reads.get((half, port, word + i)) for i in range(n)]
            if all(r is None for r in got):
                continue
            what = {r.what for r in got if r}
            if kind == "OPR" and what != {"operand"} or kind == "BLK" and "operand" in what:
                why = "a word of another kind"
                continue
            if kind == "OPR" and get(place, ADDR["OPR"], "bank") != e.rec["bank"]:
                why = "operands for the wrong bank"
                continue
            if any((half, port, word + i) in e.asked for i in range(n)):
                why = "asked twice"
                continue
            return e, got
        need(False, "request: " + why, dict(half=half, port=port, word=hex(word), words=n, kind=kind, members=members, place=hex(place)))

    def on_field(w, half, port, word, n, kind, place, members, gidx, to):
        e, got = w.owner(half, port, word, n, kind, members, place)
        me = f"record {e.n}, half {half} port {port} word {word:#x} + {n}"
        need(w.may_run(e), "asked before the wait of the record was over", me)
        need(all(got), "a field reaches beyond the words that the record needs", me)
        w.stat["fields"] += 1
        w.stat["words"] += n
        w.kinds.add(got[0].what)
        w.stat["opr" if kind == "OPR" else "blk"] += n
        for i in range(n):
            e.asked.add((half, port, word + i))
        if e.first < 0:
            e.first = w.now
        # places in the queue of the port: 6, one of them only for the running record
        q = w.open.setdefault((half, port), [])
        f = Field((half, port), word, n, kind, place, e, members > 0, gidx)
        q.append(f)
        need(len(q) <= 6, "more than 6 open fields at a port", me)
        run = next((x for x in w.entries[w.done_all:] if x.here and not w.over(x)), e)
        if e is not run:
            need(sum(1 for x in q if x.entry is not run) <= 5, "the sixth place of a port belongs to the running record", me)
        mine = (1 << w.xy[0], 1 << w.xy[1])
        g = got[0].group
        lst = get(place, ADDR["BLK"], "lst") if kind == "BLK" else 0
        if members == 0:
            need(to == mine, "a single answer has to come back to the asker", me, to)
            need(kind == "OPR" or not get(place, ADDR["BLK"], "g"), "a single answer with the mark of a group", me)
            need(g is None or g.members == 1, "a word that others want too is read alone: they would wait for ever", me, got[0].what)
        else:
            need(g is not None, "a group read of a word that only this tile needs", me, got[0].what)
            need(members == g.members, "wrong number of members", me, members, g.members)
            mask = {(x, y) for x in bits(to[0]) for y in bits(to[1])}
            need(g.must <= mask, "a member of the group does not get the word", me, sorted(g.must - mask))
            need(mask <= g.may, "somebody gets words who can have no use for them", me, sorted(mask - g.may))
            need(any(gidx & c == v & c for v, c in ((g.gidx, g.care), *g.also)), "wrong number of the group", me, hex(gidx), hex(g.gidx), hex(g.care))
            k = w.group_key(f)
            need(k not in w.groups, "one group number twice at a time", me, hex(gidx), k in w.groups and f"the other one: record {w.groups[k].entry.n}, {w.groups[k].key} word {w.groups[k].word:#x} + {w.groups[k].n}")
            w.groups[k] = f
            w.group_log[e.n, kind, half, port, gidx, word] = n, place, members, to
            if kind == "BLK":
                need(get(place, ADDR["BLK"], "g") and get(place, ADDR["BLK"], "seq") == gidx & 127 and not lst, "address of the answer of a group", me, hex(place))
            else:                                                       # the same for every tile of the rectangle: the row code comes from the token, not from the tile
                w.check_group_place(e, half, port, word, place, me, gidx)
        if kind == "BLK":
            need(not g or not members or get(place, ADDR["BLK"], "word") == word & 15, "word in the block of the first answer", me, hex(place))
            need(bool(lst) == (got[0].what == "list"), "mark `for the list reader`", me, got[0].what)
        # answers
        if members > 1:
            w.group_time[e.n, kind, half, port, gidx, word] = w.now
            if w.order:
                w.kept.append((f, e.n, kind == "BLK"))
        if not (w.order and members > 1):
            t = w.now + (int(w.g.integers(w.others[0], w.others[1] + 1)) if members > 1 else 0)
            w.answers(f, max(t, w.now))
        if w.kept:
            now = [x for x in w.kept if not w.late(*x[1:])]
            w.kept = [x for x in w.kept if x not in now]
            for x, _, _ in now:
                w.answers(x, w.now + int(w.g.integers(0, w.others[1] + 1)))

    def late(w, n, weights):
        """The other tiles of a group may be behind: in the worst case they have sent nothing that comes after the first field that this tile owes them. So a group of record n is answered only when
        this tile has asked for all groups before it: those of the records before n, and the operands of n before its weights. A tile that gets on under this rule is never the reason why all stand still."""
        for e in w.entries[w.done_all:n + 1]:
            if e.job.idle or e.ended >= 0: continue
            if any(k not in e.asked for k, r in e.job.reads.items() if r.must and r.group and r.group.members > 1 and (e.n < n or weights and r.what == "operand")):
                return True
        return False

    @staticmethod
    def group_key(f): return ("BLK", f.gidx) if f.kind == "BLK" else (*f.key, f.gidx)       # weights: one number in the whole half, or the tile mixes up two blocks

    def check_group_place(w, e, half, port, word, place, me, gidx):
        z, m = w.z, e.job.mat
        lay = get(place, ADDR["OPR"], "lay")
        need(lay == m["form"], "form of the operand words", me, lay, m["form"])
        r = next((r for r, row in enumerate(m["operands"]) if any(k == (half, port, word) for k, _ in row)), None)
        i = next(i for i, (k, _) in enumerate(m["operands"][r]) if k == (half, port, word))
        code = T.row_code(z, r)
        need(get(place, ADDR["OPR"], "row") == code and get(place, ADDR["OPR"], "word") == i, "place of operands that several tiles get", me, hex(place), code, i)
        blocks = list(dict.fromkeys((k[1], k[2] >> 4) for k, _ in m["operands"][r]))           # the blocks that this row touches, in their order
        piece = blocks.index((port, word >> 4))
        need(gidx >> 12 & 3 == piece + 1 or gidx >> 13 == 3 and gidx >> 6 & 3 == piece, "piece in the number of the group", me, hex(gidx), piece)

    def answers(w, f, t):
        """times at which the words of a field arrive"""
        lo, hi = w.lat
        if w.answer:
            due = w.answer(w, f, t)
        elif w.form == "spread":                                        # words of all fields mixed
            due = np.sort(w.g.integers(t + lo, t + hi + 1, f.n))
        elif w.form == "burst":                                         # as a port does it: one after another
            a = int(w.g.integers(t + lo, max(t + lo, t + hi - f.n) + 1))
            due = range(a, a + f.n)
        elif w.form == "hold":                                          # some fields come at the very end, all others at once
            a = t + (hi if w.g.random() < 0.2 else lo)
            due = [a] * f.n
        else:                                                           # "turn": who asks last gets first
            a = t + hi - 2 * (w.now % (hi - lo + 1)) // 2 if hi > lo else t + lo
            due = [max(a, t + lo)] * f.n
        for i, d in enumerate(due):
            w._mo(d, None, (f, i))

    def word_of(w, f, i):
        """packet of answer i of a field"""
        a = f.place
        if f.kind == "BLK":
            a += i << ADDR["BLK"]["word"][0]
        else:
            lay = get(a, ADDR["OPR"], "lay")
            a += (4 * i << ADDR["OPR"]["word"][0]) if lay == 2 else (4 >> lay) * i << ADDR["OPR"]["row"][0]
        return w.pack_mo(f.kind, f.key + (f.word + i,), a, i == 0)

    def pack_mo(w, kind, k, addr, first):
        """The free field `place` of an answer: {first word of its field, y 5, x 4 of the port}, wish of the designer of the tile, 26 December."""
        x, y = T.port_node(w.z, *k[:2])
        return head(kind, 0, 1 << w.xy[0], 1 << w.xy[1], addr, place=int(first) << 9 | y << 4 | x) << MEM_D | int.from_bytes(w.mem.word(k).tobytes(), "little")

    def on_hwr(w, v):
        h, data = v >> MEM_D, (v & (1 << MEM_D) - 1).to_bytes(256, "little")
        need(MEM_NAME.get(get(h, HDR, "kind")) == "HWR", "a tile sends only HWR on the memory plane", get(h, HDR, "kind"))
        xm, ym, far, addr, place = (get(h, HDR, n) for n in ("xm", "ym", "far", "addr", "place"))
        need(one(xm) and one(ym) and (bits(xm)[0], bits(ym)[0]) in w.node, "a result has one port as its target", bin(xm), bin(ym))
        half, port = w.node[bits(xm)[0], bits(ym)[0]]
        die = w.me.die ^ far
        k = die, half, port, addr
        e = next((e for e in w.entries[w.done_all:] if e.here and e.ended < 0 and k in e.want and k not in e.written), None)
        need(e is not None, "result: nobody expects this word (now)", dict(die=die, half=half, port=port, word=hex(addr)), "stored already" if any(k in x.written for x in w.entries) else "")
        want, who = e.want[k]
        me = f"record {e.n} ({e.job.kind}), die {die} half {half} port {port} word {addr:#x}"
        if data != bytes(want):
            i = next(i for i in range(256) if data[i] != want[i])
            need(False, "wrong result", me, f"byte {i}: {data[i]:02x}, right is {want[i]:02x}; {sum(a != b for a, b in zip(data, want))} bytes differ; row and more: {who.get(i // 64)}")
        num = w.me.number(w.z)
        if far:
            need(place >> 2 == num, "place in the bridge", me, place, num)
        else:
            need(place == num, "place at the port", me, place, num)
        p = ("far", place) if far else (half, port, place)
        need(p not in w.places, "a place is used again before its ACK", me, place)
        w.places[p] = e
        e.written.add(k)
        w.stat["hwr"] += 1
        x, y = T.port_node(w.z, half, port)

        def act():
            del w.places[p]
            e.acks += 1
            w.look_at_end(e)
        w._so(w.g.integers(w.ack[0], w.ack[1] + 1), w.to_me("ACK", put(ADDR["ACK"], place=place & 3 if far else place, what=far, y=y, x=x)), act)

    def on_add(w, h):
        a = get(h, HDR, "addr")
        value, counter, far = get(a, ADDR["ADD"], "value"), get(a, ADDR["ADD"], "counter"), get(h, HDR, "far")
        key = counter, value, get(h, HDR, "xm"), get(h, HDR, "ym")
        w.stat["add"] += 1
        why = "nobody expects this ADD"
        if (*key, far) in w.more_adds:
            w.more_adds.remove((*key, far))
            return
        for e in w.entries[w.done_all:]:
            if not e.here:
                break
            r = e.rec
            if not r["add_val"] or key != (r["add_cnt"], r["add_val"], r["add_xm"], r["add_ym"]) or far not in e.job.far or far in e.adds:
                continue
            if not w.may_run(e):
                why = "ADD before the wait of the record was over"
                continue
            if len(e.written) < len(e.want):
                why = f"ADD before the results are stored ({len(e.written)} of {len(e.want)} words)"
                continue
            if e.acks < len(e.want):
                why = f"ADD before the last ACK ({e.acks} of {len(e.want)})"
                continue
            e.adds.add(far)
            if not far and get(h, HDR, "xm") >> w.xy[0] & 1 and get(h, HDR, "ym") >> w.xy[1] & 1:
                w.add(w.g.integers(5, 40), counter, value)              # the tile itself is a target
            w.look_at_end(e)
            return
        need(False, why, dict(counter=counter, value=value, far=far, xm=bin(key[2]), ym=bin(key[3])))

    def look_at_end(w, e):
        """A record has ended when everything is stored and all ADDs are out."""
        if e.ended < 0 and w.may_run(e) and len(e.written) == len(e.want) == e.acks and e.adds == e.job.far:
            e.ended = w.now
            w.done += 1
            w.last = w.now
            while w.done_all < len(w.entries) and w.entries[w.done_all].ended >= 0:
                w.done_all += 1
            for x in w.entries:
                if isinstance(x.gate, tuple) and x.gate[1] == e.n:
                    w.open_gate(x, x.gate[2])

    done_all = 0

    def on_ack(w, h):
        a = get(h, HDR, "addr")
        need((get(h, HDR, "xm"), get(h, HDR, "ym"), get(h, HDR, "far")) == (1 << w.z.ctl[0], 1 << w.z.ctl[1], 0), "an ACK that does not go to the controller")
        need(get(a, ADDR["ACK"], "what") == 2 and get(a, ADDR["ACK"], "queue") == 0 and (get(a, ADDR["ACK"], "x"), get(a, ADDR["ACK"], "y")) == w.xy, "ACK for a record: what, queue or sender", hex(a))
        w.taken += 1
        w.stat["ack"] += 1
        for e in w.entries:                                             # a record without ADD and without results ends by this alone
            if e.here and e.ended < 0:
                w.look_at_end(e)
        need(w.taken <= w.sent, "a place given back twice")
        if w.strict:
            over = 0                                                    # records in front that have stored everything
            for e in w.entries[:w.sent]:
                if not w.over(e):
                    break
                over += 1
            need(w.taken <= over, "the place of a record is given back before it and all records before it have ended (6.4: a group number would live twice)", w.taken, over)
        else:
            need(w.taken <= sum(w.may_run(e) or e.ended >= 0 for e in w.entries), "the place of a record is given back before it has started", w.taken)

    def on_reg(w, h, v):
        a, x, data = get(h, HDR, "addr"), v >> SEC_D & (1 << SEC_X) - 1, v & 0xFFFFFFFF
        need(get(a, ADDR["REG"], "op") == 2 and (get(h, HDR, "xm"), get(h, HDR, "ym"), get(h, HDR, "far")) == (1 << w.z.ctl[0], 1 << w.z.ctl[1], 0), "a REG packet that is no answer to the controller", hex(h))
        tag = get(a, ADDR["REG"], "tag")
        r = next((r for r in w.reads if r[0] == tag), None)
        need(r is not None, "an answer to a register read that nobody has sent", tag)
        w.reads.remove(r)
        w.regs[r[1]] = data
        if r[2]:
            r[2](data)

    # --------------------------------------------------------------------------------------------------------------------------- one cycle
    def cycle(w, mi, si):
        """mi, si: the words that have left the tile at this edge (or None). -> mo word or None, so word or None, mi_ready, si_ready for the next edge"""
        w.now += 1
        if mi is not None:
            w.last = w.now
            w.on_hwr(mi)
        if si is not None:
            w.last = w.now
            h = si >> SEC_D + SEC_X
            if TRACE: w.show("<-", si)
            need(not get(h, HDR, "bad"), "header with the reserved bit set")
            k = SEC_NAME.get(get(h, HDR, "kind"))
            if k == "REQ":
                w.on_req(si)
            elif k == "ADD":
                w.on_add(h)
            elif k == "ACK":
                w.on_ack(h)
            elif k == "REG":
                w.on_reg(h, si)
            else:
                need(False, "a tile does not send this kind", k)
        w.controller()
        if w.tick: w.tick(w)
        mo = so = None
        if w.mo and w.mo[0][0] <= w.now:
            if w.gap == 0 or w.g.random() >= w.gap:
                due, _, mo, act = heapq.heappop(w.mo)
                w.stat["mo"] += 1
                w.stat["wait_mo"] += w.now - due
                if type(act) is tuple:                                  # word of a field
                    f, i = act
                    mo = w.word_of(f, i)
                    if f.first:
                        f.first = False
                        w.open[f.key].remove(f)
                    if i == f.n - 1 and f.group:
                        del w.groups[w.group_key(f)]
                    f.entry.came += 1
                elif act:
                    act.strange -= 1
        if w.so and w.so[0][0] <= w.now:
            _, _, so, act = heapq.heappop(w.so)
            if TRACE: w.show("->", so)
            if act:
                act()
        for i, (p, mean) in enumerate((w.stall, w.sstall)):             # ready goes low for a while
            if w._stop[i] > 0:
                w._stop[i] -= 1
            elif p and w.g.random() < p:
                w._stop[i] = int(w.g.geometric(1 / mean))
            w.ready[i] = w._stop[i] == 0
        if mo is not None or so is not None:
            w.last = w.now
        if w.now - w.last >= w.quiet:
            raise Fault("everything stands still", w.state())
        return mo, so, w.ready[0], w.ready[1]

    def show(w, way, v):
        h = v >> SEC_D + SEC_X
        k = SEC_NAME.get(get(h, HDR, "kind"))
        a = get(h, HDR, "addr")
        print(f"{w.now:7d} {way} {k} {' '.join(f'{n} {get(a, ADDR[k], n)}' for n in ADDR.get(k, {}))} data {v & 0xFFFFFFFF:#x}")

    def controller(w):
        """sends the next record when the tile (and every other one) has a place for it"""
        if w.sent < len(w.entries) and w.sent - w.taken < 4 and w.now >= w.recs_at:
            e = w.entries[w.sent]
            if e.before and w.done < w.sent:                            # the table changes only between two steps
                return
            if w.sent >= 4 and w.strict:                                # the slowest tile has ended the record that had this place; its words are all under way before
                if w.entries[w.sent - 4].strange:
                    return
            for a in e.before:
                w._ctl(0, w.reg_write(*a))
            w.sent += 1
            w.recs_at = w.now + int(w.g.choice([1, 1, 2, 30, 200]))

            def act():
                e.here = True
                if isinstance(e.gate, int):
                    w.open_gate(e, e.gate)
                elif w.entries[e.gate[1]].ended >= 0:
                    w.open_gate(e, e.gate[2])
                if e.job.idle and w.unasked:
                    w.strangers(e)
            w._ctl(w.g.integers(1, 30), w.to_me("REC", put(ADDR["REC"], queue=0), 0, e.rec.bits()), act)

    def strangers(w, e):
        """The tile has nothing to do in this record, others have: words of their weights come here too (6.4)."""
        m = e.job.unasked
        if not m:
            return
        t = w.now + max(20, w.lat[0])
        end = t + w.lat[1] + 3 * sum(len(ws) for _, _, _, ws in m)
        for seq, half, port, ws in m:
            due = np.sort(w.g.integers(t, end, len(ws)))
            for i, d in zip(ws, due):
                w._mo(d, w.pack_mo("BLK", (half, port, i), put(ADDR["BLK"], word=i & 15, seq=seq, chm=1, g=1), i == ws[0]), e)
                e.strange += 1
                w.stat["unasked"] += 1

    @property
    def finished(w): return w.done == len(w.entries) and w.taken == len(w.entries) and not w.mo and not w.so and not w.reads and not w.more_adds and not w.tick and not w.kept

    def end_check(w):
        need(not w.places and not w.groups and not any(w.open.values()), "something is still open at the end", w.places, w.groups)
        # a word may be used by two records, and the first one may only be allowed to read it: so requests are counted per word, not per record
        asked = Counter(k for e in w.entries for k in e.asked)
        must = Counter(k for e in w.entries if not e.job.idle for k, r in e.job.reads.items() if r.must)
        short = {k: (n, asked[k]) for k, n in must.items() if asked[k] < n}
        need(not short, "words that the result needs were never read", len(short), dict(list(short.items())[:4]))
        for e in w.entries:
            need(e.written == set(e.want), "results are missing", e.n)

    def state(w):
        out = [f"cycle {w.now}, last event {w.last}, records sent {w.sent} of {len(w.entries)}, places back {w.taken}, ended {w.done}, open places {len(w.places)}, fields open {sum(map(len, w.open.values()))}"]
        for e in w.entries[w.done_all:w.sent]:
            must = sum(r.must for r in e.job.reads.values()) if not e.job.idle else 0
            out.append(f"record {e.n} {e.job.kind}{' idle' if e.job.idle else ''}: may run {w.may_run(e)}, asked {len(e.asked)} (needs {must}), words here {e.came}, stored {len(e.written)} of {len(e.want)}, ACKs {e.acks}, ADDs {len(e.adds)} of {len(e.job.far)}")
        return "\n  ".join(out)


def entry(z, me, mem, rec, table, gate=0, units=None):
    """Plans a record, puts its operands into the memory, works out what has to come out."""
    j = T.plan(z, me, rec, table)
    af = rec["add_far"]
    j.far = set() if not rec["add_val"] else {0} if af == 0 else {1} if af == 1 else {0, 1}
    j.unasked = []
    if j.kind == "att" and not j.idle:
        T.add_entries(z, me, j, units)
        items = np.zeros(-(-rec["top"] // 32) * 32 + 64, np.uint64)
        g = np.random.default_rng([mem.seed, rec["tag"], 99])
        noise = {}
        for (k, at), u in zip(j.att["list"], units):
            b = noise.setdefault(k, bytearray(g.integers(0, 256, 256, np.uint8).tobytes()))
            b[at:at + 8] = (int(u) | int(g.integers(0x3F00, 0x4400)) << 32).to_bytes(8, "little")
        for k, b in noise.items():
            assert k not in mem.kind and k not in mem.fixed, "a list lies on other data"
            mem.fixed[k] = bytes(b)
    if j.kind == "mat" and j.idle:                                      # what the others of my column and row of rectangles read
        j.unasked = strangers_of(z, me, rec)
    for k, r in j.reads.items():
        if k not in mem.fixed:
            mem.set(k, dict(query=mem.query, codes=mem.codes, weight=mem.codes, poison="poison", entry="entry", items="items")[r.fill[0]] if r.what != "weight" or r.fill[0] == "poison" else mem.weights)
    for _, h, p, ws in j.unasked:
        for i in ws:
            mem.set((h, p, i), mem.weights)
    return Entry(rec, j, T.results(z, me, j, mem) if not j.idle else {}, gate=gate)


def strangers_of(z, me, rec):
    """Weights of my place in the rectangle, read by other rectangles while mine is idle: [(seq, half, port, words)]"""
    N, mi, gn, rects = T.rectangle(z, me, rec)
    if T.is_error(z, rec) or not any(0 <= rec["sfirst"] + g <= rec["slast"] for g in range(rects)):
        return []
    total, b0, tag = (rec["beats1"] + 1) * rec["outs"], (rec["base"] >> 6) + mi * rec["bstep"], rec["tag"] & 3
    out = []
    for n in range(-(-total // 64)):
        p, place = T.port_place(z, b0 + n & (1 << 25) - 1)
        out.append((tag << 5 | n % 32, me.half, p, [place * 16 + i for i in range(min(16, -(-total // 4) - 16 * n))]))
    return out
