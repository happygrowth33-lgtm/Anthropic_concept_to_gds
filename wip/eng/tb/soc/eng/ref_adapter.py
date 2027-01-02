"""What the adapter of an expert engine has to do, written from docs/design/soc.md (5.3, 5.5, 8, 11): where the sums of a layer lie, how they are cut into packets,
which packets may stand on the way at the same time, when a layer has ended. Nothing in here looks at the circuit.

  Site       place of an engine: size of the die, die and half, channels; address rule, tokens
  packets    what the network brings: records, activations, choices, ADD
  Judge      reads the log of the network model (every word in both directions with its cycle) and says what is wrong

  python tb/soc/eng/ref_adapter.py       tests the reference: against tools/soc/rules.py, and with faults planted in a good log
"""
import random
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(1, str(ROOT / "studies/soc_arch"))
import records as R                                                     # noqa: E402

# decisions of 26 December, 16:15 UTC (mail round2.md, D1 to D10), as long as records.py does not have them
NEW = dict(eng_layer=[("lasts", 8 * 32 + 24, 8, "")], eng_copy=[("win", 5, 1, "")], eng_const=[("ahead", 13 * 32 + 26, 2, "")])
DW, XW, HW = 512, 64, 58                                                # word of the second plane = {header, extra, data}
KIND = R.SEC
NAME = {v: k for k, v in KIND.items()}


def fields(table, x): return {n: x >> b & (1 << w) - 1 for n, b, w, _ in table}


def put(table, **v):
    f, x = {n: (b, w) for n, b, w, _ in table}, 0
    for n, a in v.items():
        a = int(a)
        assert 0 <= a < 1 << f[n][1], (n, a, f[n])
        x |= a << f[n][0]
    return x


def word(kind, xm, ym, far=0, extra=0, data=0, **addr):
    """a word of the second plane as a number"""
    h = put(R.HEADER, xm=xm, ym=ym, far=far, addr=put(R.ADDR[kind], **addr), kind=KIND[kind])
    assert h >> HW == 0 and extra >> XW == 0 and data >> DW == 0
    return (h << XW | extra) << DW | data


def split(d):
    """word -> kind, header, fields of the address, extra, data"""
    h = d >> DW + XW
    f = fields([x for x in R.HEADER if x[0] != "place"], h)
    k = NAME.get(f["kind"], "?")
    return k, f, fields(R.ADDR.get(k, []), f["addr"]), d >> DW & (1 << XW) - 1, d & (1 << DW) - 1


one = lambda m: m.bit_length() - 1 if m and m & m - 1 == 0 else -1      # number of the only bit, -1: none or several


class Site:
    """An engine: which die it is made for, where it stands. sizes as in tools/soc/dies.toml, typed again here."""
    DIES = dict(
        chip=dict(low=2, half=1, vt=3, die=1, sets=16, port_lg=4, port_y=((5, 0), (7, 12)), engine=((0, 4), (0, 8)), ctl=(0, 6), vec_y=6),
        demo=dict(low=2, half=0, vt=1, die=0, sets=4, port_lg=1, port_y=((0,),), engine=((0, 1),), ctl=(0, 3), vec_y=3),
    )

    def __init__(s, name="demo", die=0, half=0, nch=2):
        s.name, s.d, s.h, s.nch = name, die, half, nch
        s.__dict__.update({k if k not in ("half", "die") else k + "_lg": v for k, v in s.DIES[name].items()})
        s.x, s.y = s.engine[half]
        s.stack = s.d << s.half_lg | s.h
        s.stacks = 1 << s.half_lg + s.die_lg
        s.vecs = 1 << s.vt
        s.tokens = min(s.sets << s.low + s.half_lg + s.vt + s.die_lg, 1024)     # the engine of today knows 1,024 tokens

    # T = {set, die, vector tile, half, low}: the half drops out of the line v
    def die_of(s, T): return T >> s.low + s.half_lg + s.vt & (1 << s.die_lg) - 1
    def half_of(s, T): return T >> s.low & (1 << s.half_lg) - 1
    def line(s, T): return (T >> s.low + s.half_lg) * (1 << s.low) + T % (1 << s.low)
    def tile_of(s, T): return s.die_of(T), (T >> s.low + s.half_lg & s.vecs - 1) + 1, s.vec_y

    # 6.1: a = 31 bits, units of 64 bytes in a half
    def port(s, a):
        b, p = a >> 6, 0
        if s.port_lg == 4:                                              # the remainder of the block number, read as a polynomial of nibbles over GF(16), x^4 + x + 1
            n = [b >> 4 * i & 15 for i in range(7)]
            for v in reversed(n):
                p = p << 1
                if p & 16: p ^= 0b10011
                p ^= v
            return p
        while b: p, b = p ^ b & (1 << s.port_lg) - 1, b >> s.port_lg
        return p

    def place(s, a):
        """port, 256-byte word of the port, quarter"""
        return s.port(a), (a >> 6 >> s.port_lg) * 16 + (a >> 2) % 16, a % 4

    def node(s, h, p):
        rows = s.port_y[h]
        cols = (1 << s.port_lg) // len(rows)
        return p % cols + 1, rows[p // cols]

    def port_at(s, x, y):
        """(half, port) of a node or None"""
        for h, rows in enumerate(s.port_y):
            cols = (1 << s.port_lg) // len(rows)
            for i, r in enumerate(rows):
                if y == r and 1 <= x <= cols: return h, i * cols + x - 1
        return None

    def unit_of(s, T, f, g, c):
        """address of the 32 sums of group g of channel c"""
        return f["sbase"] + s.line(T) * f["sstep"] + s.stack * f["kstep"] + s.nch * g + c


# ------------------------------------------------------------------------------------------------------------ numbers
def bf16(codes):
    """FP32 codes -> BF16 codes: nearest, a tie to the even one; the largest finite number instead of infinity; a zero is +0"""
    c = np.asarray(codes, np.uint32).astype(np.uint64)
    sign, m = c >> np.uint64(31), c & np.uint64(0x7FFFFFFF)
    up = (m + np.uint64(0x7FFF) + (m >> np.uint64(16) & np.uint64(1))) >> np.uint64(16)     # + half less one, + one more if odd
    up = np.minimum(up, np.uint64(0x7F7F))
    out = np.where(m < np.uint64(0x00800000), 0, up)                    # below the smallest normal number: zero (the engine never gives such numbers, see eng_fadd)
    return (out | np.where(out > 0, sign << np.uint64(15), 0)).astype(np.uint16)


def expect_layer(site, f, sums):
    """{token: FP32 codes} -> {(die, half, unit): 64 bytes}"""
    out = {}
    for T, v in sums.items():
        b = bf16(v).astype("<u2").reshape(-1, 32)
        for i, row in enumerate(b):
            out[site.die_of(T), site.half_of(T), site.unit_of(T, f, i // site.nch, i % site.nch)] = row.tobytes()
    return out


# ------------------------------------------------------------------------------------------------------------ what comes in
def rec(site, kind, queue, **f):
    fld = {n: (b, w) for n, b, w, _ in R.REC[kind] + NEW.get(kind, [])}
    x = 0
    for n, v in f.items():
        b, w = fld[n]
        assert 0 <= int(v) < 1 << w, (n, v, w)
        x |= int(v) << b
    return word("REC", 1 << site.x, 1 << site.y, data=x, queue=queue)


def act_words(site, abase, T, codes, scales):
    """activations of a token: 128 numbers and eight scales a packet"""
    c, sc = np.asarray(codes).reshape(-1, 8, 16), np.asarray(scales).reshape(-1, 8)
    out = []
    for i in range(len(c)):
        x = 0
        for k in range(8):
            w = int(sc[i, k]) << 64 | sum(int(v) << 4 * j for j, v in enumerate(c[i, k]))
            x |= w << 72 * k
        out.append(x)
    e = [1 << site.x, 1 << site.y]
    return [word("ACT", *e, extra=x >> DW, data=x & (1 << DW) - 1, word=abase + T * 64 + i) for i, x in enumerate(out)]


def cho_words(site, sent, per=8, whole=0, mark=None):
    """choices of one sender [(token, slot, expert, gate)], the last one with the mark. whole = k: only complete tokens in a packet. Nothing to send: a packet with the mark alone, with a token of the sender (mark)"""
    ch = lambda T, i, e, g, last=0, valid=1: put(R.FIELD64["CHO choice"], gate=g, expert=e, slot=i, token=T, last=last, valid=valid)
    x = [ch(*q, last=int(i == len(sent) - 1)) for i, q in enumerate(sent)] or [ch(mark or 0, 0, 0, 0, last=1, valid=0)]
    n = per // whole * whole if whole and sent else per
    return [word("CHO", 1 << site.x, 1 << site.y, data=sum(v << 64 * i for i, v in enumerate(x[a:a + n]))) for a in range(0, len(x), n)]


def reg_word(site, byte, op, tag, data=0, x=1, y=1, far=0, strobe=15):
    """register access: op 0 read, 1 write; the answer goes to (x, y). The packet counts words of 32 bits, the map of section 13 bytes"""
    return word("REG", 1 << site.x, 1 << site.y, extra=put(R.EXTRA["REG"], x=x, y=y, far=far, strobe=strobe), data=data, offset=byte >> 2, op=op, tag=tag)


def add_word(site, counter, value): return word("ADD", 1 << site.x, 1 << site.y, value=value, counter=counter)


# ------------------------------------------------------------------------------------------------------------ the judge
class Judge:
    """log: [(cycle, "O" or "I", word)] in the order of the cycles: O left the adapter, I came to it.
    layers: [dict(f = fields of eng_layer, want = {(die, half, unit): 64 bytes})] in the order in which the adapter gets the records."""
    WORDS = 16                                                          # of a collector

    def __init__(s, site, layers, singles=False, copies=(), others=()):
        """copies: fields of eng_copy, in the order of the records; others: ADDs (xm, ym, far, counter, value) that somebody else wants, for example for errors"""
        s.site, s.layers, s.singles, s.copies, s.others = site, layers, singles, [dict(f=f) for f in copies], list(others)
        s.wrong, s.count = [], {}
        s.events, s.answers = [], []
        s.t_first, s.t_last = {}, {}

    def say(s, t, text):
        if len(s.wrong) < 40: s.wrong.append(f"{t}: {text}")
        s.count[text.split(":")[0]] = s.count.get(text.split(":")[0], 0) + 1

    def run(s, log, final=True):
        z = s.site
        want, of = {}, {}                                               # what still has to come; which layer it belongs to
        for i, l in enumerate(s.layers):
            for k, v in l["want"].items():
                want.setdefault(k, []).append((i, v))
        coll = {}                                                       # (die, half, port) -> [next place, {place: [word, quarters, bytes, state]}]     state: 0 filling, 1 on its way
        open_words = [0] * len(s.layers)                                # quarters of a layer that are not acknowledged
        left = [len(l["want"]) for l in s.layers]
        added = [0] * len(s.layers)
        due_add = [([0, 1] if l["f"].get("add_far", 0) == 2 else [l["f"].get("add_far", 0)]) if l["f"].get("add_val", 0) else [] for l in s.layers]
        due_add = [list(v) for v in due_add]
        got_rec = {0: 0, 1: 0, 2: 0}                                    # records that came, by queue, and not yet acknowledged
        cho = {}                                                        # sender -> packets not acknowledged
        ev_open = 0
        s.quarters = s.words = 0
        for t, way, d in log:
            k, h, a, x, data = split(d)
            if h["bad"]: s.say(t, "header: the reserved bit is not 0")
            if way == "I":
                if k == "REC": got_rec[a["queue"]] += 1
                elif k == "CHO":
                    w = s.sender(data)
                    cho[w] = cho.get(w, 0) + 1
                elif k == "ACK" and a["what"] != 2:                     # D3: queue = 1 says that the port stands in the other die
                    at = z.port_at(a["x"], a["y"])
                    die = z.d ^ (a["queue"] == 1)
                    c = coll[die, *at]
                    e = c[1].pop(a["place"], None)
                    assert e and e[3] == 1, "the network model answers what nobody sent"
                    for i in e[4]: open_words[i] -= 1
                elif k == "ACK": ev_open -= 1
                continue
            # ---- from the adapter
            if k == "HWQ":
                e = fields(R.EXTRA["HWQ"], x)
                px, py = one(h["xm"]), one(h["ym"])
                at = z.port_at(px, py)
                die = z.d ^ h["far"]
                s.quarters += 1
                if at is None or h["far"] and not z.die_lg:
                    s.say(t, f"target: a sum goes to node ({px}, {py}), far {h['far']}, there is no port")
                    continue
                if (e["coll"], e["x"], e["y"], e["far"]) != (z.stack, z.x, z.y, h["far"]): s.say(t, f"sender: collector {e['coll']}, x {e['x']}, y {e['y']}, far {e['far']} instead of {(z.stack, z.x, z.y, h['far'])}")
                if e["single"] and not s.singles: s.say(t, "single: a word of four quarters is sent as single ones")
                # the address backwards: the block number has the place in its high bits, the port gives the low ones
                bl = a["word"] >> 4 << z.port_lg
                bl |= z.port(bl << 6) ^ at[1]
                u = bl << 6 | (a["word"] & 15) << 2 | e["quarter"]
                key = die, at[0], u
                li = None
                if not want.get(key):
                    s.say(t, f"place: nobody expects 64 bytes in die {die}, half {at[0]}, unit {u} (port {at[1]}, word {a['word']}, quarter {e['quarter']})" if key not in of else f"twice: die {die}, half {at[0]}, unit {u} has been stored already")
                else:
                    li, v = want[key].pop(0)
                    of[key] = li
                    left[li] -= 1
                    open_words[li] += 1
                    s.t_first.setdefault(li, t); s.t_last[li] = t
                    b = data.to_bytes(64, "little")
                    if b != v and key not in s.layers[li].get("loose", ()):
                        j = next(i for i in range(32) if b[2 * i:2 * i + 2] != v[2 * i:2 * i + 2])
                        s.say(t, f"value: layer {li}, die {die}, half {at[0]}, unit {u}, number {j}: {b[2 * j + 1]:02x}{b[2 * j]:02x} instead of {v[2 * j + 1]:02x}{v[2 * j]:02x}")
                c = coll.setdefault((die, *at), [0, {}])
                p = e["cplace"]
                if p in c[1] and c[1][p][3] == 1:
                    s.say(t, f"collector: port {(die, *at)}, word {p} is used again before its ACK")
                    continue
                if p not in c[1]:
                    if p != c[0]: s.say(t, f"turn: port {(die, *at)}, word {p} of the collector instead of {c[0]}")
                    c[0] = (p + 1) % s.WORDS
                    c[1][p] = [a["word"], 0, e["single"], 0, []]
                w = c[1][p]
                if w[0] != a["word"]: s.say(t, f"mixed: port {(die, *at)}, place {p} holds a quarter of word {w[0]} and gets one of word {a['word']}")
                if w[1] >> e["quarter"] & 1: s.say(t, f"quarter: port {(die, *at)}, place {p} gets quarter {e['quarter']} twice")
                w[1] |= 1 << e["quarter"]
                if li is not None: w[4].append(li)
                if e["single"] or w[1] == 15: w[3] = 1; s.words += 1
            elif k == "ADD":
                tgt = (h["xm"], h["ym"], a["counter"], a["value"])
                i = next((i for i, l in enumerate(s.layers) if due_add[i] and (l["f"]["add_xm"], l["f"]["add_ym"], l["f"]["add_cnt"], l["f"]["add_val"]) == tgt and h["far"] in due_add[i]), None)
                if i is None:
                    c = next((c for c in s.copies if c.get("t_add") is None and (c["f"]["add_xm"], c["f"]["add_ym"], c["f"]["add_cnt"], c["f"]["add_val"]) == tgt and h["far"] == c["f"]["add_far"]), None)
                    if c: c["t_add"] = t; continue
                    if (*tgt[:2], h["far"], *tgt[2:]) in s.others: s.others.remove((*tgt[:2], h["far"], *tgt[2:])); continue
                    s.say(t, f"ADD: nobody expects xm {tgt[0]:x}, ym {tgt[1]:x}, counter {tgt[2]}, value {tgt[3]}, far {h['far']}")
                    continue
                due_add[i].remove(h["far"])
                added[i] += 1
                s.layers[i].setdefault("t_add", t)
                if left[i] or open_words[i]: s.say(t, f"early: ADD of layer {i}, {left[i]} pieces have not been sent, {open_words[i]} have no ACK")
                if any(due_add[j] for j in range(i)): s.say(t, f"order: layer {i} ends before an older one")
            elif k == "ACK":
                if a["what"] != 2: s.say(t, f"ACK: what = {a['what']}"); continue
                if (a["x"], a["y"]) != (z.x, z.y): s.say(t, f"ACK: sender ({a['x']}, {a['y']}) instead of ({z.x}, {z.y})")
                who = z.d ^ h["far"], one(h["xm"]), one(h["ym"])
                if a["place"] != (h["far"] if a["queue"] == 3 else 0): s.say(t, f"ACK: place = {a['place']}, far = {h['far']}")      # D3: place = 1 says to the vector tile that the adapter stands in the other die
                if a["queue"] == 3:
                    if cho.get(who, 0) < 1: s.say(t, f"ACK: vector tile {who} has no packet of choices open")
                    else: cho[who] -= 1
                elif a["queue"] < 3:
                    if who != (z.d, *z.ctl): s.say(t, f"ACK: a record is acknowledged to {who}")
                    if got_rec[a["queue"]] < 1: s.say(t, f"ACK: queue {a['queue']} has no record open")
                    else: got_rec[a["queue"]] -= 1
                else: s.say(t, f"ACK: queue {a['queue']}")
            elif k == "REC":
                who = z.d ^ h["far"], one(h["xm"]), one(h["ym"])
                if who != (z.d, *z.ctl) or a["queue"]: s.say(t, f"event: goes to {who}, queue {a['queue']}")
                ev_open += 1
                if ev_open > 4: s.say(t, f"event: {ev_open} on their way, there are 4 places")
                s.events.append((t, fields(R.EVENT, data)))
            elif k == "REG": s.answers.append((t, h, a, x, data))
            else: s.say(t, f"kind: {k} ({h['kind']}) leaves the adapter")
        if final:
            for i, l in enumerate(s.layers):
                if left[i]: s.say(-1, f"missing: {left[i]} of {len(l['want'])} pieces of layer {i} never came")
                if open_words[i]: s.say(-1, f"open: {open_words[i]} pieces of layer {i} without an ACK")
                if due_add[i]: s.say(-1, f"no end: ADD of layer {i} to {due_add[i]} is missing")
            for i, c in enumerate(s.copies):
                if c["f"]["add_val"] and c.get("t_add") is None: s.say(-1, f"no end: ADD of copy {i} is missing")
            if s.others: s.say(-1, f"no end: ADDs {s.others} are missing")
            if any(got_rec.values()): s.say(-1, f"places: records without an ACK {got_rec}")
            if any(cho.values()): s.say(-1, f"places: choices without an ACK {cho}")
        return not s.wrong

    def sender(s, data):
        """who sent a packet of choices: the vector tile of the token in choice 0, also if it is not valid (proposal in the mail of 26 December)"""
        c = fields(R.FIELD64["CHO choice"], data & (1 << 64) - 1)
        return s.site.tile_of(c["token"])


# ------------------------------------------------------------------------------------------------------------ test of the reference
def good_log(site, layers, r, lat=(160, 380)):
    """a log as a faultless adapter would make it: four quarters in a row, places in turn, never one before its ACK"""
    log, t, turn, busy, ack = [], 10, {}, {}, []
    def pay(now):
        for x in sorted([a for a in ack if a[0] <= now]): log.append((x[0], "I", x[1])); ack.remove(x); busy.pop(x[2])
    for l in layers:
        for u in sorted({(d, h, u >> 2) for d, h, u in l["want"]}, key=lambda _: r.random()):
            d, h, w = u
            p, pw, _ = site.place(w << 2)
            n = turn.get((d, h, p), 0)
            while (d, h, p, n) in busy: t += 1; pay(t)
            turn[d, h, p] = (n + 1) % 16
            x, y = site.node(h, p)
            for q in range(4):
                e = put(R.EXTRA["HWQ"], quarter=q, coll=site.stack, single=0, x=site.x, y=site.y, far=d ^ site.d, cplace=n)
                log.append((t, "O", word("HWQ", 1 << x, 1 << y, d ^ site.d, e, int.from_bytes(l["want"][d, h, w << 2 | q], "little"), word=pw)))
                t += 1
            busy[d, h, p, n] = 1
            ack.append((t + r.randint(*lat), word("ACK", 1 << site.x, 1 << site.y, 0, place=n, what=0, x=x, y=y, queue=d ^ site.d), (d, h, p, n)))
            pay(t)
        while ack: t += 1; pay(t)
        f = l["f"]
        for far in [0, 1] if f["add_far"] == 2 else [f["add_far"]]: log.append((t, "O", word("ADD", f["add_xm"], f["add_ym"], far, value=f["add_val"], counter=f["add_cnt"]))); t += 1
    return log


def self_test(seed=1):
    r, n = np.random.default_rng(seed), 0
    # address rule and tokens against the rules of the table tool
    sys.path.insert(1, str(ROOT / "tools/soc"))
    import rules
    for name in ("chip", "demo"):
        z, s = rules.Die(name), Site(name)
        a = r.integers(0, 1 << 31, 4000)
        assert (np.array([s.port(int(v)) for v in a]) == z.port(a >> 6)).all(), "port"
        for v in map(int, a[:500]):
            p, w, q = s.place(v)
            assert w == int(z.place(v >> 6)) << 4 | v >> 2 & 15 and q == v & 3
            for h in range(z.H): assert s.node(h, p) == z.port_node(h, p) and s.port_at(*s.node(h, p)) == (h, p)
        for T in range(z.tokens):
            d, h, ln = (int(i) for i in z.cut(T))
            assert (s.die_of(T), s.half_of(T), s.line(T)) == (d, h, ln), (name, T)
            n += 1
        assert [tuple(e) for e in z.engine] == list(s.engine) and tuple(z.ctl) == s.ctl and z.vec_y == s.vec_y
    # numbers against the arithmetic of the vector unit
    sys.path.insert(1, str(ROOT / "tb/vec"))
    import soc_ref
    x = np.concatenate([r.integers(0, 1 << 32, 200000, dtype=np.uint32), np.array([0, 0x80000000, 0x7F7FFFFF, 0xFF7FFFFF, 0x7F7F8000, 0x7F7F7FFF, 0x00800000, 0x007FFFFF, 0x3F808000, 0x3F818000, 0x3F807FFF], np.uint32)])
    x = x[((x >> 23 & 255) != 255) & (((x >> 23 & 255) != 0) | (x << 1 == 0))]
    ours, theirs = bf16(x), soc_ref.to_bf16(x.view(np.float32))
    d = np.flatnonzero(ours != theirs)
    assert not len(d), [(hex(x[i]), hex(ours[i]), hex(theirs[i])) for i in d[:4]]
    # a good log passes, a log with a fault does not
    rr = random.Random(seed)
    for name, die, half in (("chip", 1, 0), ("chip", 0, 1), ("demo", 0, 0)):
        site = Site(name, die, half, 2)
        layers = []
        for i in range(3):
            f = dict(sbase=4096 * (5 + i) * 7, sstep=64, kstep=16, add_xm=0x1FE if name == "chip" else 6, add_ym=1 << site.vec_y, add_cnt=3 + i, add_val=1 + i, add_far=2 if name == "chip" else 0)
            sums = {int(T): r.integers(0x3F000000, 0x40000000, 512, dtype=np.uint32) for T in r.choice(site.tokens, min(12, site.tokens), replace=False)}
            layers.append(dict(f=f, want=expect_layer(site, f, sums)))
        fresh = lambda: [dict(f=l["f"], want=dict(l["want"])) for l in layers]
        log = good_log(site, layers, rr)
        j = Judge(site, fresh())
        assert j.run(log), j.wrong[:5]
        out = [i for i, x in enumerate(log) if x[1] == "O" and split(x[2])[0] == "HWQ"]
        adds = [i for i, x in enumerate(log) if x[1] == "O" and split(x[2])[0] == "ADD"]
        H, X = DW + XW, DW
        flip = lambda i, bit: [(*x[:2], x[2] ^ 1 << bit) if n == i else x for n, x in enumerate(log)]
        mid = out[len(out) // 2]
        faults = {
            "a bit of a number": flip(mid, 77),
            "wrong quarter": flip(mid, X),
            "wrong word of the port": flip(mid, H + 29),
            "wrong collector": flip(mid, X + 2),
            "wrong place in the collector": flip(mid, X + 16),
            "sender on the wrong die": flip(mid, X + 15),
            "single instead of four": flip(mid, X + 5),
            "wrong half or port": [(*x[:2], x[2] ^ 3 << H + one(split(x[2])[1]["xm"])) if n == mid and split(x[2])[1]["xm"] == 2 else (*x[:2], x[2] ^ 3 << H + one(split(x[2])[1]["xm"]) - 1) if n == mid else x for n, x in enumerate(log)],
            "a piece is missing": log[:mid] + log[mid + 1:],
            "a piece comes twice": log[:mid] + [log[mid]] + log[mid:],
            "ADD before the last ACK": (lambda k: log[:k] + [log[adds[0]]] + log[k:adds[0]] + log[adds[0] + 1:])(adds[0] - 1),
            "no ADD": log[:adds[-1]] + log[adds[-1] + 1:],
            "ADD with another value": flip(adds[0], H + 29),
            "ADD to another counter": flip(adds[0], H + 29 + 8),
            "ADD to other nodes": flip(adds[0], H + 1),
            "ADD twice": log[:adds[0]] + [log[adds[0]]] + log[adds[0]:],
            "reserved bit": flip(mid, H + 28),
            "wrong kind": flip(mid, H + 54),
        }
        if name == "chip": faults["other die"] = flip(mid, H + 27)
        # a place is used again before its ACK: move all ACKs to the end of their layer
        late, hold = [], []
        for x in log:
            if x[1] == "I": hold.append(x)
            else:
                if split(x[2])[0] == "ADD": late += hold; hold = []
                late.append(x)
        crowded = any(sum(1 for d, h, u in l["want"] if (d, h, site.port(u)) == key) > 64 for l in layers for key in {(d, h, site.port(u)) for d, h, u in l["want"]})
        if crowded: faults["place used before its ACK"] = late + hold
        for what, bad in faults.items():
            j = Judge(site, fresh())
            try: ok = j.run(bad)
            except AssertionError as e: ok = False; j.wrong = [str(e)]
            assert not ok, f"{name}: the judge does not see: {what}"
            n += 1
        print(f"judge on {name}, die {die}, half {half}: {len(out)} pieces good, {len(faults)} planted faults all seen{' (one with places)' if crowded else ''}")
    print("reference: all right")


if __name__ == "__main__":
    self_test(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
