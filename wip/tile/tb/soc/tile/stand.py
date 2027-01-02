"""A tile that is only a program: it does what a record asks for, word by word through the two sockets, with faults on request. It exists to test the bench before (and beside) the RTL.
It takes shares and sums from tile_ref.py, so it can not show a mistake in there; check_ref.py does that."""
import numpy as np

import tile_ref as T
import world as W
from world import ADDR, EXTRA, HDR, MEM_D, R, REQF, REQTAB, SEC_D, SEC_X, get, put, sec

FAULTS = """bank swap early_add cut alone members seven sixth place twice lost early_start early_back stranger no_idle_add wrong_half counter0 length edge dead gidx row_code zero_fill late_ack bad_far no_wait_idle stale_table
minus_zero""".split()


class Got:
    def __init__(g): g.w = {}
    def word(g, k): return np.frombuffer(g.w[k], np.uint8)


class Stand:
    def __init__(s, z, me, fault=None, ahead=2, seed=1):
        s.z, s.me, s.f, s.ahead = z, me, fault, ahead
        s.cnt, s.table, s.raw = [0] * 64, [T.Request() for _ in range(64)], {}
        s.queue, s.mi, s.si = [], [], []                                # records; words that wait for the sockets
        s.open = {}                                                     # (kind, place without the word) -> (record, key of the first word, first number)
        s.port_open, s.places, s.g = {}, {}, np.random.default_rng(seed)
        s.xy = me.xy(z)
        s.t, s.bank = 0, [{}, {}]

    def sec(s, kind, x, y, addr=0, extra=0, data=0, far=0): s.si.append(sec(kind, 1 << x, 1 << y, addr, extra, data, far))

    def cycle(s, mo, so, mi_ready, si_ready):
        s.t += 1
        if so is not None:
            s.take(so)
        if mo is not None:
            s.word(mo)
        s.work()
        return s.mi.pop(0) if s.mi and mi_ready else None, s.si.pop(0) if s.si and si_ready else None

    # ---- second plane
    def take(s, v):
        h, x, d = v >> SEC_D + SEC_X, v >> SEC_D & (1 << SEC_X) - 1, v & (1 << SEC_D) - 1
        k, a = W.SEC_NAME[get(h, HDR, "kind")], get(h, HDR, "addr")
        if k == "ADD":
            c = get(a, ADDR["ADD"], "counter")
            if c or s.f == "counter0":
                s.cnt[c] = s.cnt[c] + get(a, ADDR["ADD"], "value") & 0xFFFF
        elif k == "REG":
            off = get(a, ADDR["REG"], "offset") << 2
            if get(a, ADDR["REG"], "op") == 1:
                base = R.REGS["REQTAB1" if s.me.half and s.f != "wrong_half" else "REQTAB"]
                if off < 0x100:
                    if off:
                        s.cnt[off >> 2] = d & 0xFFFF
                elif base <= off < base + 0x400 and not (s.f == "stale_table" and s.t > 3000):
                    n = off - base >> 2
                    s.raw[n] = d & 0xFFFFFFFF
                    v = sum(s.raw.get(n & ~3 | i, 0) << 32 * i for i in range(4))
                    s.table[n >> 2] = T.Request(**{f: get(v, REQTAB, f) for f in REQTAB})
            else:
                s.sec("REG", get(x, EXTRA["REG"], "x"), get(x, EXTRA["REG"], "y"), put(ADDR["REG"], offset=off >> 2, op=2, tag=get(a, ADDR["REG"], "tag")), 0, s.cnt[off >> 2] if off < 0x100 else 0)
        elif k == "REC":
            s.queue.append(dict(bits=d, state="wait", got=Got()))
        elif k == "ACK":
            what, pl = get(a, ADDR["ACK"], "what"), get(a, ADDR["ACK"], "place")
            key = ("far", s.me.number(s.z) << 2 | pl) if what == 1 else (s.port(a), pl)
            r = s.places.pop(key, None)
            if r:
                r["acks"] += 1

    def port(s, a):
        x, y = get(a, ADDR["ACK"], "x"), get(a, ADDR["ACK"], "y")
        return next((h, p) for h in range(s.z.halves) for p in range(1 << s.z.port_lg) if T.port_node(s.z, h, p) == (x, y))

    # ---- words from memory
    def word(s, v):
        h, data = v >> MEM_D, (v & (1 << MEM_D) - 1).to_bytes(256, "little")
        kind, a = W.MEM_NAME[get(h, HDR, "kind")], get(h, HDR, "addr")
        f = s.open.get((kind, a))
        if f is None:
            if s.f == "stranger" and get(a, ADDR["BLK"], "g"):          # takes what it never asked for
                s.odd = data
            else:
                assert kind == "BLK" and get(a, ADDR["BLK"], "g"), "an answer to no question"
            return
        del s.open[kind, a]
        r, k, first = f
        if s.f == "stranger" and getattr(s, "odd", None):
            data, s.odd = s.odd, None
        if s.f == "swap" and get(a, ADDR["BLK"], "word") == 1 and kind == "BLK" and s.g.random() < 0.05:
            data = data[1:] + data[:1]
        r["got"].w[k] = data
        r["miss"] -= 1
        if first:
            s.port_open[k[:2]].remove(r)

    # ---- records
    def work(s):
        for n, r in enumerate(s.queue[:4]):
            if r["state"] == "wait":
                rec = r.setdefault("rec", s.decode(r["bits"]))
                if T.signed(s.cnt[rec["wait_cnt"]] - rec["wait_val"] & 0xFFFF, 16) < 0 and s.f != "early_start":
                    if s.f != "no_wait_idle" or not s.plan(rec).idle:
                        break
                r["job"] = s.plan(rec)
                if not r["job"].idle and any(not q["job"].idle and q["rec"]["bank"] == rec["bank"] for q in s.queue[:n]):
                    break                                               # its bank is still in use
                r["asks"], r["miss"], r["acks"], r["out"] = [], 0, 0, {}
                r["state"] = "end" if r["job"].idle else "load"
                if not r["job"].idle:
                    r["asks"] = s.asks(r["job"], ("list",) if r["job"].kind == "att" else ("operand", "weight"))
                    if r["job"].kind == "att":
                        r["asks"] += s.asks(r["job"], ("operand",))
                if s.f == "early_back":
                    s.back(r)
            if r["state"] == "load":
                s.send_asks(n, r)
                if not r["asks"] and not r["miss"]:
                    j = r["job"]
                    if j.kind == "att" and "units" not in j.att:
                        units = [int.from_bytes(bytes(r["got"].word(k)[at:at + 8]), "little") & 0x1FFFFF for k, at in j.att["list"]]
                        T.add_entries(s.z, s.me, j, units)
                        r["asks"] = s.asks(j, ("entry",))
                    elif n == 0:                                        # the results
                        if s.f == "cut":
                            T.round_mant, keep = lambda a, b: (a >> max(0, a.bit_length() - b) if a.bit_length() > b else a << b - a.bit_length(), a.bit_length() - b), T.round_mant
                        ops = {k for row in (j.att or j.mat)["operands"] for k, _ in row}
                        if j.rec["keep"]: r["got"].w.update(s.bank[j.rec["bank"]])                  # what the last loader of this bank has left there
                        s.bank[j.rec["bank"]] = {k: r["got"].w[k] for k in ops if k in r["got"].w}
                        out = T.results(s.z, s.me, j, r["got"])
                        if s.f == "cut":
                            T.round_mant = keep
                        r["store"] = [(k, bytes(b)) for k, (b, _) in out.items()]
                        s.g.shuffle(r["store"])
                        r["all"] = len(r["store"])
                        if s.f == "twice": r["store"].append(r["store"][0]); r["all"] += 1
                        if s.f == "lost": r["store"].pop(); r["all"] -= 1
                        if s.f == "minus_zero": r["store"] = [(k, bytes(0x80 if r["rec"]["e4"] and x == 0 else x for x in b)) for k, b in r["store"]]
                        if s.f == "zero_fill": r["store"] = [(k, bytes(b[:192]) + bytes([1]) * 64 if not any(b[192:]) else b) for k, b in r["store"]]
                        r["state"] = "store"
            if r["state"] == "store":
                s.stores(r)
                if not r["store"] and (r["acks"] >= r["all"] or s.f == "early_add" and r["acks"] >= r["all"] - 1):
                    r["state"] = "end"
            if r["state"] == "end" and n == 0:
                rec = r["rec"]
                if rec["add_val"] and not (s.f == "no_idle_add" and r["job"].idle):
                    for far in ((0,), (1,), (0, 1))[min(rec["add_far"], 2)]:
                        s.si.append(sec("ADD", rec["add_xm"], rec["add_ym"], put(ADDR["ADD"], value=rec["add_val"], counter=rec["add_cnt"]), far=far ^ (s.f == "bad_far")))
                if s.f != "early_back":
                    s.back(r)
                s.queue.pop(0)
                return

    def back(s, r): s.sec("ACK", *s.z.ctl, put(ADDR["ACK"], place=0, what=2, y=s.xy[1], x=s.xy[0], queue=0))

    def decode(s, b):
        kind = T.KIND_OF[b & 3]
        f = {n: b >> lo & (1 << w) - 1 for n, (lo, w) in T.FIELDS[kind].items() if n != "op"}
        return T.Rec(kind, **{n: T.signed(v, T.SIGNED[n]) if n in T.SIGNED else v for n, v in f.items()})

    def plan(s, rec):
        table = [T.Request(**{**q.__dict__, "live": 1}) for q in s.table] if s.f == "dead" else s.table
        if s.f == "length":
            table = [T.Request(**{**q.__dict__, "len": q.len + 1}) for q in table]
        return T.plan(s.z, s.me, rec, table)

    def asks(s, j, what):
        """fields: [half, port, first word, words, Read]"""
        out = []
        for k in sorted((k for k, r in j.reads.items() if r.what in what and r.must), key=lambda k: (k[0], k[1], k[2])):
            r = j.reads[k]
            if out and out[-1][:2] == list(k[:2]) and out[-1][2] + out[-1][3] == k[2] and k[2] & 15 and out[-1][4].group is r.group and (r.what != "operand" or s.joins(j, k)):
                out[-1][3] += 1
            else:
                out.append([*k, 1, r])
        s.g.shuffle(out)
        return out

    def joins(s, j, k):
        """operands of more than two beats: only the words of one row in one field"""
        if j.kind == "att" or j.mat["beats"] > 2:
            return any(row[i][0] == k and i >= 4 for row in (j.att or j.mat)["operands"] for i in range(0, len(row), 4))
        return False

    def row_of(s, j, k):
        z, ops = s.z, (j.att or j.mat)["operands"]
        r, i = next((r, i) for r, row in enumerate(ops) for i, (q, _) in enumerate(row) if q == k)
        lay = 2 if j.kind == "att" else j.mat["form"]
        if j.kind == "mat":
            r = T.row_code(z, r)
        s.piece = (ops[[row[i][0] for row in ops].index(k)][0][0][2] % 16 + i // 4) // 16           # number of the block that this row has begun
        return put(ADDR["OPR"], word=i, row=r ^ (s.f == "row_code"), bank=j.rec["bank"] ^ (s.f == "bank"), lay=lay)

    def send_asks(s, n, r):
        room = 6 if s.f != "seven" else 99
        if n and s.f != "sixth": room -= 1
        while r["asks"] and len(s.si) < 2:
            pick = next((i for i, a in enumerate(r["asks"][:12]) if len(s.port_open.get((a[0], a[1]), [])) < room and not s.busy(a)), None)
            if pick is None:
                return
            h, p, w, m, rd = r["asks"].pop(pick)
            j, k, g = r["job"], (h, p, w), rd.group
            if rd.what == "operand":
                place = s.row_of(j, k)
                gidx = 0 if not g else g.gidx | s.piece + 1 << 12 if g.care == 0x4FFF else g.gidx | s.piece << 6
            else:
                if g:
                    seq = g.gidx & 127
                else:                                                   # a free number of the buffer
                    seq = next(q for q in range(128) if not any(("BLK", put(ADDR["BLK"], word=i, seq=q, chm=1, lst=int(rd.what == "list"), g=0)) in s.open for i in range(16)))
                place, gidx = put(ADDR["BLK"], word=w & 15, seq=seq, chm=1, lst=int(rd.what == "list"), g=int(g is not None)), g.gidx if g else 0
            if s.f == "gidx" and g: gidx ^= 32
            kind = "OPR" if rd.what == "operand" else "BLK"
            for i in range(m):
                lay = get(place, ADDR["OPR"], "lay")
                a = place + (i if kind == "BLK" else (4 * i if lay == 2 else (4 >> lay) * i << 7))
                assert (kind, a) not in s.open, (kind, hex(a), n, j.rec, rd.what, (h, p, hex(w), m), s.open[kind, a][1:], s.open[kind, a][0]["rec"])
                s.open[kind, a] = r, (h, p, w + i), i == 0
            r["miss"] += m
            s.port_open.setdefault((h, p), []).append(r)
            x, y = T.port_node(s.z, h, p)
            may = sorted(g.may) if g else [s.xy]
            xm, ym = 0, 0
            for a, b in may: xm, ym = xm | 1 << a, ym | 1 << b
            members = g.members if g else 0
            if s.f == "alone": members, xm, ym = 0, 1 << s.xy[0], 1 << s.xy[1]
            if s.f == "members" and members: members += 1
            if s.f == "edge" and w & 15: w -= 1
            f = put(REQF, word=w, words=m - 1, place=place, gidx=gidx if members else 0, valid=1)
            s.sec("REQ", x, y, 0, put(EXTRA["REQ"], rxm=xm, rym=ym, rkind=int(kind == "OPR"), members=members), f << 64 * (x - 1))

    def busy(s, a):
        """the number of this group is still in use: block n + 32 only after block n"""
        g = a[4].group
        return g is not None and a[4].what == "weight" and any(k == "BLK" and get(q, ADDR["BLK"], "g") and get(q, ADDR["BLK"], "seq") == g.gidx & 127 for k, q in s.open)

    def stores(s, r):
        num = s.me.number(s.z)
        for i, (k, b) in enumerate(r["store"][:8]):
            die, h, p, w = k
            far = die ^ s.me.die
            places = [("far", num << 2 | q) for q in range(4)] if far else [((h, p), num)]
            free = [q for q in places if q not in s.places or s.f == "place"]
            if free and len(s.mi) < 2:
                s.places[free[0]] = r
                if s.f == "late_ack" and s.g.random() < 0.01: s.places.pop(free[0])
                x, y = T.port_node(s.z, h, p)
                s.mi.append(W.head("HWR", 0, 1 << x, 1 << y, w, far, free[0][1]) << MEM_D | int.from_bytes(b, "little"))
                r["store"].pop(i)
                return
