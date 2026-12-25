"""What the write path of an HBF channel must do, written from the specification (OCP HBF v0.7.0, 5.4, table 13, 5.7, 11.5.2) and
from the plan of the base die (sections 2.4, 2.5, 3.4), not from the RTL.

The bench logs every handshake; Check() goes through the log in the order of time:
 - every command gets one answer, on its port, with its ID and packet type, not before its last beat; equal IDs in order;
 - Model says what the answer must be. It is a second implementation of the rules, with lists of pages per block instead of
   the tables of the RTL. Commands are judged in the order in which they were accepted. From inside the RTL it takes only the
   moment at which hbf_wr_dir looks at something, because the rules leave open what happens to things that meet in one cycle;
 - the array holds exactly what was answered with status 0: right place, scrambled, encoded, nothing else;
 - a read of a page that waits gets the pieces that have come in, others are marked; no read sees data older than an
   accepted write; pages leave the read buffers two cycles after AWREADY, and the write path some cycles after the table has them;
 - a read that finds its page in a page buffer asks nobody. So nothing may lie there that the host knows to be over: a page
   written since then, a block written anew from page 0, retired or taken away;
 - a plane is taken from the read path only for erase and program, and some cycles around them.
"""
from collections import Counter, defaultdict

import numpy as np

OK, ADDR, OVER, FIELD, LIMIT, TIME, SKIP, PREV, PROG = 0, 0x01, 0x02, 0x03, 0x04, 0x05, 0x16, 0x26, 0x07
DEAD, HEAT, STOP = 0x18, 0x19, 0x3D             # information in the upper digit
NAMES = {OK: "good", ADDR: "0x1", OVER: "0x2", FIELD: "0x3", LIMIT: "0x4", TIME: "0x5", SKIP: "0x6/1", PREV: "0x6/2", PROG: "0x7",
         DEAD: "0x8/1", HEAT: "0x9/1", STOP: "0xD/3"}
MASK32 = 0xFFFFFFFF
STEP = np.array([(j * 0x9E3779B9) & MASK32 for j in range(16)], dtype=np.uint32)


def pattern(num, beats):
    """Beats of command number num, one row of 16 words of 32 bits each."""
    b = np.asarray(beats, dtype=np.uint32)
    return (np.uint32(num << 6 & MASK32) | b)[:, None] ^ STEP


# ---------------------------------------------------------------- scrambler and code
def _taps():
    """For each cell the bits of {page of the block, plane, beat} that it follows, and its constant."""
    t, c = [], []
    for j in range(512):
        h = (j + 1) * 0xB5F55337 & MASK32
        h ^= h >> 16
        m = (1 + h % 3) << 14
        for s in (2, 6, 10):
            if (h >> s) % 9 != 8:
                m ^= 1 << (16 + (h >> s) % 9)
        m ^= 1 << (6 + (h >> 14) % 8)
        for s in (17, 20):
            if (h >> s) % 7 != 6:
                m ^= 1 << ((h >> s) % 7)
        t.append(m)
        c.append(h.bit_count() & 1)
    return np.array(t, dtype=np.uint32), np.array(c, dtype=np.uint8)


TAPS, CONST = _taps()


def parity(x):
    x = x ^ x >> 16
    x = x ^ x >> 8
    x = x ^ x >> 4
    x = x ^ x >> 2
    return (x ^ x >> 1) & 1


def scramble(pg, plane, beats):
    """Pattern of these beats, one row of 512 bits each."""
    key = np.uint32(pg << 14 | plane << 6) | np.asarray(beats, dtype=np.uint32)
    return parity(key[:, None] & TAPS).astype(np.uint8) ^ CONST


def _checks():
    """Check bits and parity cell of every single data bit: BCH over GF(2^10), x^10+x^3+1, t = 6."""
    alog, x = [], 1
    for _ in range(1023):
        alog.append(x)
        x = x << 1 ^ (0x409 if x & 0x200 else 0)
    log = {v: i for i, v in enumerate(alog)}
    g, seen = 1, set()
    for s in range(1, 12, 2):
        coset = {s * 2**k % 1023 for k in range(10)}
        if coset & seen:
            continue
        seen |= coset
        m = [1]
        for r in coset:
            m = [(alog[(log[a] + r) % 1023] if a else 0) ^ b for a, b in zip(m + [0], [0] + m)]
        m = sum(b << i for i, b in enumerate(m))
        p = 0
        for i in range(m.bit_length()):
            if m >> i & 1:
                p ^= g << i
        g = p
    rows, r = [], 1 << 59                       # r = x^(59+i) mod g for data bit i
    for _ in range(512):
        r <<= 1
        if r >> 60 & 1:
            r ^= g
        rows.append([r >> k & 1 for k in range(60)] + [(r.bit_count() + 1) & 1])
    return np.array(rows, dtype=np.uint8)


CHECKS = _checks()


def cells(num, beats, pg, plane, at):
    """576 cells of beats of command num, stored at the places `at` of a page: one row each, cell 0 first."""
    d = np.unpackbits(pattern(num, beats).view(np.uint8), axis=1, bitorder="little") ^ scramble(pg, plane, at)
    c = d.astype(np.uint16) @ CHECKS & 1
    return np.hstack([d, c.astype(np.uint8), np.zeros((len(d), 3), np.uint8)])


def bits(text, words):
    """A hexadecimal number of 576-cell words as rows of cells, word 0 first."""
    raw = np.frombuffer(bytes.fromhex(text.rjust(words * 144, "0")), np.uint8)[::-1]
    return np.unpackbits(raw, bitorder="little").reshape(words, 576)


# ---------------------------------------------------------------- the rules
class Cmd:
    __slots__ = ("t", "port", "id", "addr", "len", "user", "num", "page", "beat", "beats", "last", "answer", "t_b", "want", "unit", "seen", "n")

    def __init__(self, n, t, port, id, addr, len, user, num):
        self.n, self.t, self.port, self.id, self.addr, self.len, self.user, self.num = n, t, port, id, addr, len, user, num
        self.page, self.beat = addr >> 12, addr >> 6 & 63
        self.beats, self.last, self.answer, self.t_b, self.want, self.unit, self.seen = [], None, None, None, None, None, None

    def pieces(self):
        return range(self.beat, self.beat + self.len + 1)

    def __repr__(self):
        return (f"command {self.num} (t={self.t} port={self.port} id={self.id} page={self.page:#x} beat={self.beat} len={self.len} "
                f"user={self.user:#x} looked at {self.seen} answered {self.t_b})")


class Unit:
    """A page that waits."""
    def __init__(self, page, t, slot):
        self.page, self.t0, self.slot = page, t, slot
        self.cmds, self.have = [], {}           # have: piece -> (command, beat of it)
        self.asked = self.first = self.opened = False
        self.code, self.t1, self.t_tab = None, None, None       # t_tab: from here on hbf_blk has it in its table

    def full(self, t):
        """All 64 pieces have come in before t."""
        return len(self.have) == 64 and all(len(c.beats) > c.len and c.beats[-1] < t for c in self.cmds)


class Model:
    """Blocks and the pages that wait for them: gen[block] = [list of pages of the older round, list of the newer one]."""
    def __init__(self, bits_in, blk_lg, pl_lg, cfg):
        self.bits_in, self.blk_lg, self.pl_lg, self.cfg = bits_in, blk_lg, pl_lg, cfg
        self.wait = defaultdict(lambda: [[]])   # block -> rounds, each a list of units that are alive
        self.slot, self.units, self.stat = {}, [], Counter()

    def split(self, page):
        pl = page & (1 << self.pl_lg) - 1
        return page >> self.pl_lg + self.blk_lg << self.pl_lg | pl, page >> self.pl_lg & (1 << self.blk_lg) - 1

    def find(self, rnd, pg):
        return next((u for u in rnd if self.split(u.page)[1] == pg), None)

    def round_of(self, u):
        b, _ = self.split(u.page)
        return next(r for r in self.wait[b] if u in r)

    def static(self, c):
        """Wrong in itself, whatever else is going on."""
        if c.user & 0x1FB or c.addr & 63 or c.beat + c.len > 63:
            return FIELD
        return ADDR if c.page >> self.bits_in else None

    def command(self, t, c, slot, may):
        """may["must"]: code that the state of the channel (stop, heat, too much waiting) demands"""
        c.seen = t
        c.want = self.static(c)
        if c.want is not None:
            return
        b, pg = self.split(c.page)
        u = self.find(self.wait[b][-1], pg)
        if may["must"]:
            c.want = may["must"]
            return u
        if u is None:
            if pg == 0 and self.wait[b][-1]:
                self.wait[b].append([])
                assert len(self.wait[b]) == 2, f"three rounds of block {b}"
            u = Unit(c.page, t, slot)
            self.wait[b][-1].append(u)
            assert slot not in self.slot or self.slot[slot].code is not None, f"slot {slot} twice"
            self.slot[slot] = u
            self.units.append(u)
        elif any(i in u.have for i in c.pieces()):
            c.want = OVER
            return
        u.have.update((i, (c, i - c.beat)) for i in c.pieces())
        u.cmds.append(c)
        c.unit = u

    def close(self, u, code, t):
        """The unit leaves with this code. The answers of its commands are settled."""
        u.code, u.t1 = code, t
        for c in u.cmds:
            c.want = code
        self.round_of(u).remove(u)
        self.stat[NAMES[code] + " page"] += 1

    def tidy(self, b):
        """An older round that is empty is over: the page 0 of the newer one is the next page of the block."""
        w = self.wait[b]
        if len(w) == 2 and not w[0]:
            w.pop(0)
        if len(w) == 2 and not self.find(w[1], 0):          # the page 0 is gone: one round again
            assert not w[1], "pages behind a page 0 that is gone"
            w.pop()

    def drop(self, u, code, t):
        """The unit is given up. What waits behind it in its round can not be written any more, except when the unit
        itself was only a second copy."""
        b, pg = self.split(u.page)
        rnd = self.round_of(u)
        self.close(u, code, t)
        if code != OVER:
            behind = {PROG: PREV, DEAD: ADDR, ADDR: ADDR, SKIP: SKIP, PREV: PREV, HEAT: HEAT, STOP: STOP}.get(code, SKIP)
            for v in [v for v in rnd if self.split(v.page)[1] > pg and not v.opened]:
                self.close(v, behind, t)
        self.tidy(b)

    def asked(self, t, u, status, nxt):
        """hbf_blk has said which page it waits for."""
        if u.code is not None:
            return
        b, pg = self.split(u.page)
        w = self.wait[b]
        newer = len(w) == 2 and u in w[1]
        before = self.find(self.round_of(u), pg - 1)
        if status == ADDR:
            return self.drop(u, ADDR, t)
        u.asked = True
        if pg == 0:
            return
        if (newer or self.find(self.round_of(u), 0)) and before is None:
            return self.drop(u, SKIP, t)
        if newer or self.find(self.round_of(u), 0):
            return
        if status:
            return self.drop(u, status, t)
        if pg < nxt:
            return self.drop(u, OVER, t)
        if pg > nxt and before is None:
            return self.drop(u, SKIP, t)

    def turn(self, u):
        """Is it this page's turn? (A page hbf_blk has not been asked about may be there already, then it will get 0x2.)"""
        b, pg = self.split(u.page)
        return u.asked and u in self.wait[b][0] and all(self.split(v.page)[1] >= pg for v in self.wait[b][0] if v.asked)


class Log:
    def __init__(self, path):
        self.ev = defaultdict(list)
        self.rows = []
        with open(path) as f:
            for line in f:
                w = line.split()
                if w[0] in "ZMSF":
                    self.ev[w[0]].append(w[1:])
                else:
                    self.rows.append((w[0], *(int(x, 16) if w[0] == "A" and i == 3 else int(x) for i, x in enumerate(w[1:]))))
        self.now = self.rows[-1][1] if self.rows else 0


class Check:
    def __init__(self, path, pl_lg, blk_lg, lb_w, cfg, hold=True, most=(1 << 10) - 32, skip=0, places=64):
        self.log, self.cfg, self.most, self.skip, self.places = Log(path), cfg, most, skip, places
        self.pl_lg, self.blk_lg, self.np = pl_lg, blk_lg, 1 << pl_lg
        self.m = Model(pl_lg + blk_lg + lb_w, blk_lg, pl_lg, cfg)
        self.stat = Counter()
        self.cmds = []
        self.run()
        self.answers()
        self.array()
        self.reads()
        self.buffers()
        self.planes(hold)
        self.stat.update(self.m.stat)

    # ------------------------------------------------------------ everything in the order of time
    def run(self):
        m, sev = self.m, [(0, 0, 0, 0)]                             # changes of severe, stop, flush
        port_q = [[] for _ in range(4)]                             # commands whose beats are still to come
        ids = defaultdict(list)                                     # (port, id) -> commands without an answer
        fifo, self.sets = [], []                                    # sets: (from cycle, most pages, time limit)
        self.tab, self.gone, self.program = {}, [], {}              # what the tables of hbf_blk say
        inv = Counter()
        self.inv_block = defaultdict(list)
        self.busy = Counter()                                       # pages that take a place, by their last answer
        self.done_at = defaultdict(list)
        self.wiped = defaultdict(list)
        self.over_at = {}                                           # block -> its old contents are gone since then
        self.over_for = defaultdict(list)                           # block -> [since when, who tells the host: a page or a time, why]
        place = {}                                                  # block -> physical block
        self.limits = []
        for r in self.log.rows:
            k, t = r[0], r[1]
            if k == "A":
                c = Cmd(len(self.cmds), *r[1:])
                self.cmds.append(c)
                fifo.append(c)
                port_q[c.port].append(c)
                ids[c.port, c.id].append(c)
                inv[t + 2, c.page & 0x7FFFFF] += 1
            elif k == "W":
                c = port_q[r[2]][0]
                assert c.num == r[3], f"beat of command {r[3]}, expected one of {c}"
                c.beats.append(t)
                if len(c.beats) == c.len + 1:
                    c.last = t
                    port_q[r[2]].pop(0)
            elif k == "B":
                port, i, resp, user = r[2:]
                assert ids[port, i], f"t={t}: answer with ID {i} on port {port}, nobody waits for it"
                c = ids[port, i].pop(0)
                assert c.last is not None and c.last < t, f"answer at {t} before the last beat: {c}"
                c.t_b = t
                assert user & 3 == c.user & 3, f"packet type {user & 3}: {c}"
                code = (user >> 6) << 4 | user >> 2 & 15
                assert resp == (0 if code == 0 else 2), f"BRESP {resp} with status {code:#x}: {c}"
                c.answer = code
                self.stat[NAMES.get(code, hex(code))] += 1
            elif k == "C":
                sev.append(r[1:])
            elif k == "D":
                # skip: steps by which the test has set the clock of the time limit forward; more than 2**32 - 2 cannot be counted
                self.sets.append((*r[1:3], min(r[3], 2 ** 32 - 2) - self.skip if r[3] else 0))
            elif k == "I":
                if r[3]:
                    self.inv_block[r[2]].append(t)
                else:
                    inv[t, r[2]] -= 1
            elif k == "T":
                self.done_at[r[2]].append((t, r[3], r[4]))
                if r[3] == 0:
                    place[r[2]] = r[4]
            elif k == "Q":
                qop, b, pg, status, phys = *r[2:6], r[7]
                here = qop in (1, 4) and not status and pg == 0 and phys == place.get(b, b >> self.pl_lg)
                if here or qop == 2 and not status and pg == 0 or status == 8 or qop > 1 and status == 1:
                    self.over_at[b] = t, "rewritten" if not status else "retired"
            elif k == "Y":
                self.wiped[r[2]].append(t)
                self.over_for[r[2]].append([t, None, "taken away"])
            elif k == "y":
                next(x for x in reversed(self.over_for[r[2]]) if x[1] is None)[1] = t
            elif k == "O":
                self.step(t, r[2:], fifo, sev)
        assert not fifo, f"{len(fifo)} commands were never looked at"
        late = [x for x, n in inv.items() if n]
        assert not late, f"pages not taken out of the read buffers 2 cycles after AWREADY: {late[:5]}"

    def setting(self, t, i, pick, back=8):
        """Settings that were valid shortly before t, that is in the last `back` cycles; pick = max or min if there are more."""
        n = [s[i] for a, s in enumerate(self.sets) if s[0] <= t and (a + 1 == len(self.sets) or self.sets[a + 1][0] > t - back)]
        return pick(n)

    def flags(self, t, sev):
        """(value now, was it the same for some cycles) for severe, stop or flush"""
        new = sev[-1]
        old = sev[-2] if len(sev) > 1 else new
        steady = t - new[0] > 6
        return (new[1], bool(new[2] or new[3])), (old[1], bool(old[2] or old[3])), steady

    def step(self, t, r, fifo, sev):
        """One step of hbf_wr_dir. What it decided is only used where the rules leave a choice, and is checked there."""
        op, slot, page, yes, code, more = r
        m = self.m
        now, old, steady = self.flags(t, sev)
        states = [now] if steady else [now, old]
        code = code >> 4 << 4 | code & 15
        if op == 0:
            c = fifo.pop(0)
            assert m.static(c) is not None or c.page == page, f"t={t}: looked at page {page:#x} instead of {c}"
            must = {STOP if s[1] else HEAT if s[0] else None for s in states}
            must = code if yes and code in must else None if None in must else must.pop()
            if m.static(c) is None and not must and yes and code == LIMIT:
                self.limits.append((t, c, m.command(t, c, slot, {"must": LIMIT}) is not None))
                return
            m.command(t, c, slot, {"must": must})
            if c.want is None and not c.unit.cmds[:-1]:
                alive = sum(u.code is None for u in m.units)
                assert alive <= self.setting(t, 1, max), f"t={t}: {alive} pages wait"
            return
        if op == 7:                                                 # block taken away
            b = page >> self.blk_lg + self.pl_lg << self.pl_lg | page & self.np - 1
            for rnd in list(m.wait[b]):
                for u in [u for u in rnd if not u.opened]:
                    m.close(u, SKIP, t)
            m.wait[b] = [[u for rnd in m.wait[b] for u in rnd]]
            return
        u = m.slot[slot]
        assert u.page == page, f"t={t}: slot {slot} has page {u.page:#x}, not {page:#x}"
        b, pg = m.split(page)
        status, info, nxt = more & 15, more >> 4 & 7, more >> 7
        if op == 1:
            m.asked(t, u, info << 4 | status, nxt)
        elif op == 8:
            assert u.code is None and m.turn(u), f"t={t}: page {page:#x} is not the next one of its block"
            assert u.full(t), f"t={t}: page {page:#x} is not complete"
            u.opened = True
        elif op in (2, 5):                                          # OPEN, or another block after a failed erase
            if status:
                m.drop(u, info << 4 | status, t)
        elif op == 3:                                               # DONE
            if status:
                m.drop(u, info << 4 | status, t)
            else:
                m.close(u, OK, t)
                m.tidy(b)
                u.t_tab = max(x[0] for x in self.done_at[b] if x[1] == pg and x[0] <= t)
                # The table shows the page 2 cycles or more before the answer of the model; 6 cycles after the answer it can still
                # be found here, so nobody who asks both at slightly different times misses it
                assert t - u.t_tab >= 8, f"t={t}: page {page:#x} leaves the write path {t - u.t_tab} cycles after it is in the table"
        elif op == 4:
            assert status in (1, 7)
            m.drop(u, status, t)
        if op in (2, 3, 4, 5) and u.code is not None and b in self.over_at:
            since, why = self.over_at.pop(b)
            self.over_for[b].append([since, u, why])
        if op == 6 and yes:                                         # given up
            assert u.code is None and not u.opened, f"t={t}: page {page:#x} given up although it is on its way"
            why = HEAT if any(s[0] for s in states) and code == HEAT else None
            if code == STOP:
                lost = self.spoiled(u, sev)
                why = STOP if lost or (any(s[1] for s in states) and not u.full(t - 8)) else None
            if code == TIME:
                # up to 64 pages may be over their time at once, given up one by one; the limit may have changed since then
                T = self.setting(t, 2, lambda n: min((x for x in n if x), default=0), back=1000) * 1024
                assert T and t - u.t0 > T, f"t={t}: page {page:#x} of {u.t0} given up too early"
                since = max(a for a, _, x in self.sets if a <= t and x == T // 1024)
                assert t - max(u.t0 + T, since) < 2 * 1024 + 400, f"t={t}: page {page:#x} of {u.t0} given up too late"
                why = TIME if not u.full(t - 8) else None
            assert why == code, f"t={t}: page {page:#x} given up with {NAMES.get(code, code)}, and nothing asks for that"
            m.drop(u, code, t)

    @staticmethod
    def spoiled(u, sev):
        """Has a beat of the page come in during a flush?"""
        on = [(a[0], b[0]) for a, b in zip(sev, sev[1:] + [(1 << 60, 0, 0, 0)]) if a[3]]
        return any(a <= t + 2 and t - 2 <= b for c in u.cmds for t in c.beats for a, b in on)

    # ------------------------------------------------------------ answers
    def answers(self):
        for c in self.cmds:
            assert c.answer is not None, f"no answer: {c}"
            if c.want != c.answer:
                raise AssertionError(f"{NAMES.get(c.answer, hex(c.answer))} instead of {NAMES.get(c.want, c.want)}: {c}")
        # 0x4: as many pages as allowed, or as there are places, were not answered when the command was accepted; or too many commands wait
        for t, c, known in self.limits:
            n = 0 if known else sum(u.t0 < t and max(x.t_b for x in u.cmds) >= c.t for u in self.m.units)
            k = sum(x.t < t and x.t_b + 20 > t for x in self.cmds)
            assert n >= min(self.setting(t, 1, min), self.places) or k >= self.most, f"t={t}: 0x4 although only {n} pages and {k} commands wait: {c}"
        # nothing incomplete stays for ever
        T = self.sets[0][2] * 1024 if len({s[2] for s in self.sets}) == 1 else 0
        for u in self.m.units:
            assert u.code is not None, f"page {u.page:#x} of {u.t0} has no end"
            if T and u.code != TIME:
                full = max((c.beats[c.len] for c in u.cmds), default=0)
                assert len(u.have) < 64 or min(full, u.t1) - u.t0 <= T + 2 * 1024 + 400, f"page {u.page:#x} of {u.t0} came too late, but was taken"

    # ------------------------------------------------------------ what is in the array
    def array(self):
        good = defaultdict(dict)                                    # block -> page of the block -> unit
        ev = [(u.t_tab, 1, u) for u in self.m.units if u.code == OK] + [(t, 0, b) for b, ts in self.wiped.items() for t in ts]
        for _, k, x in sorted(ev, key=lambda e: e[:2]):
            if not k:
                good[x].clear()
                continue
            b, pg = self.m.split(x.page)
            if pg == 0:
                good[b].clear()
            assert pg == len(good[b]), f"page {pg} of block {b} is not the next one"
            good[b][pg] = x
        self.good = good
        have = {}
        for w in self.log.ev["Z"]:
            have[int(w[0]), int(w[1]), int(w[2])] = w[3]
        if not self.log.ev["M"]:
            return
        for b, n, phys, failed, retired in (map(int, w) for w in self.log.ev["M"]):
            if not failed and not retired:
                assert n == len(good[b]), f"block {b}: {n} pages in the table, {len(good[b])} answered with 0"
            for pg in range(min(n, len(good[b]))):
                self.page_is(good[b][pg], [have[b, pg, i] for i in range(32)], f"block {b} page {pg}")
                self.stat["page read back"] += 1

    def page_is(self, u, text, where, pairs=range(32)):
        b, pg = self.m.split(u.page)
        got = np.vstack([bits(x, 2) for x in text])
        want = np.zeros_like(got)
        row = {p: i for i, p in enumerate(q for i in pairs for q in (2 * i, 2 * i + 1))}
        for c in u.cmds:
            at = [i for i in c.pieces() if i in row]
            if at:
                want[[row[i] for i in at]] = cells(c.num, [i - c.beat for i in at], pg, b & self.np - 1, at)
        wrong = np.flatnonzero((got != want).any(axis=1))
        assert not len(wrong), f"{where}: words {wrong.tolist()[:8]} differ, {int((got != want).sum())} cells"

    # ------------------------------------------------------------ reads
    def reads(self):
        per = defaultdict(list)
        for c in self.cmds:
            if self.m.static(c) is None:
                per[c.page].append(c)
        units = defaultdict(list)
        for u in self.m.units:
            units[u.page].append(u)
        fw = defaultdict(list)
        for w in self.log.ev["F"]:
            fw[int(w[1])].append((int(w[0]), int(w[2]), int(w[3]), w[4], w[5]))
        sensed = defaultdict(list)
        for w in self.log.ev["S"]:
            sensed[int(w[1])].append((int(w[0]), int(w[2]), w[3]))
        for r in self.log.rows:
            if r[0] == "s":
                t, page = r[1:]
                b, pg = self.m.split(page)
                got = [sensed[page].pop(0) for _ in range(8)]
                # the last good write of the page that was finished before
                u = [u for u in units[page] if u.code == OK and u.t1 < t]
                if u and not any(u[-1].t_tab <= x < t for x in self.wiped[b]) \
                     and not any(v.code == OK and u[-1].t1 < v.t1 < t for v in units[page - (pg << self.pl_lg)] if pg):
                    self.page_is(u[-1], [g[2] for g in got], f"read of page {page:#x} at {t}", [g[1] for g in got])
                    self.stat["page sensed"] += 1
            if r[0] != "K":
                continue
            t, page, tag, hit, part = r[1:]
            self.stat["look-ups, " + ("hit" if hit else "no hit")] += 1
            # must be found: accepted before, and hbf_blk does not have it yet
            must = [c for c in per[page] if c.t < t and c.unit and (c.unit.code == OK and t < c.unit.t1 - 1)]
            may = [c for c in per[page] if c.t < t and t <= max(c.t_b, c.unit.t1 if c.unit else 0) + 2]
            assert hit or not must, f"t={t}: page {page:#x} not found, but it waits: {must[0]}"
            assert may or not hit, f"t={t}: page {page:#x} found, but nothing waits"
            # the youngest page of this address that was in the table then
            u = sorted((u for u in units[page] if u.t0 < t + 1 and u.t1 >= t - 1), key=lambda u: -u.t0)
            sure = u and u[0].t0 < t - 3 and u[0].t1 > t + 1        # no doubt which one it is
            if sure:
                u = u[:1]
            if hit and not part and sure:
                early = [c for c in u[0].cmds if c.beats[0] < t - 4]
                assert not early, f"t={t}: page {page:#x} is said to be empty, but it has beats of {early[0]}"
            if not (hit and part):
                continue
            got, fw[tag] = fw[tag][:32], fw[tag][32:]
            assert [g[1] for g in got] == list(range(32)) and got[0][0] > t, f"t={t}: page {page:#x} in buffer {tag} not delivered"
            assert u, f"t={t}: page {page:#x} delivered, but it does not wait"
            end = got[0][0]
            best = None
            for v in u:
                try:
                    self.forward(v, got, t, end)
                    best = None
                    break
                except AssertionError as e:
                    best = best or e
            if best:
                raise best
            self.stat["page forwarded"] += 1

    def forward(self, u, got, t, end):
        for tt, pair, there, d1, d0 in got:
            for i, (flag, d) in enumerate(((there & 1, d0), (there >> 1, d1))):
                c, k = u.have.get(2 * pair + i, (None, 0))
                came = c and c.beats[k]
                if flag:
                    assert c and came < end, f"t={t}: page {u.page:#x} beat {2 * pair + i} is said to be there, but it is not"
                    want = int.from_bytes(pattern(c.num, [k]).tobytes(), "little")
                    assert int(d, 16) == want, f"t={t}: page {u.page:#x} beat {2 * pair + i} has other data"
                    self.stat["beats forwarded"] += 1
                else:
                    assert c is None or came > t - 4 or self.spoil(c), f"t={t}: page {u.page:#x} beat {2 * pair + i} has come in at {came}, but is missing"
                    self.stat["beats missing"] += 1

    def spoil(self, c):
        return any(r[0] == "C" and r[4] for r in self.log.rows)

    def buffers(self):
        """Reads that were served from a page buffer, filled at time s."""
        per = defaultdict(list)
        for c in self.cmds:
            per[c.page].append(c)
        over = {b: [(a, min(c.t_b for c in w.cmds) if isinstance(w, Unit) else w, why) for a, w, why in x] for b, x in self.over_for.items()}
        for r in self.log.rows:
            if r[0] != "h":
                continue
            t, page, s = r[1:]
            for since, told, why in over.get(self.m.split(page)[0], []):
                assert not (s < since and told is not None and t > told), \
                    f"t={t}: page {page:#x} read from a buffer filled at {s}, but its block is {why} since {since}, and the host knows it since {told}"
            new = [c for c in per[page] if s <= c.t and c.t + 2 <= t]
            assert not new, f"t={t}: page {page:#x} read from a buffer filled at {s}, before {new[0]}"
            self.stat["read from a buffer"] += 1

    # ------------------------------------------------------------ planes
    def planes(self, hold):
        """How long planes are away from the read path, not counting the time in which reads still use them."""
        up, free, op, ends = {}, {}, defaultdict(list), {}
        lent = {}
        self.over = []                                              # cycles on top of the erase and program
        self.turns = []                                             # cycles from giving a plane back to the turn of a read that waited then
        last_done = {b: ts for b, ts in self.done_at.items()}
        for r in self.log.rows:
            k, t = r[0], r[1]
            if k == "U":
                up[r[2]], free[r[2]], op[r[2]] = t, t, []
            elif k == "G":
                free[r[2]] = t
            elif k == "L":
                lent[r[2]] = t
            elif k == "R":
                self.stat["read had its turn"] += 1
                if r[3]:
                    self.turns.append(r[3])
            elif k == "P":
                op[r[2]].append((t, r[3], r[4]))
                ends[r[2]] = None
            elif k == "E":
                ends[r[2]] = t
                if op[r[2]]:
                    op[r[2]][-1] += (t,)
            elif k == "V":
                p = r[2]
                if p in lent:
                    del lent[p]
                    self.stat["plane lent"] += 1
                elif op[p]:
                    work = sum(o[3] - o[0] for o in op[p])
                    kinds = "".join("PE"[o[1] - 1] for o in op[p])
                    self.over.append((t - free[p] - work, kinds, p, t))
                    self.stat["plane taken for " + kinds] += 1
                    if kinds.endswith("P") and "E" in kinds and hold:
                        # page 0: the block leaves the read buffers before the plane goes back
                        x = [i for page, ts in self.inv_block.items() if page & self.np - 1 == p for i in ts if ends[p] < i < t]
                        assert x, f"plane {p} given back at {t} without an invalidation of its block"
                else:
                    self.stat["plane given up"] += 1
        self.worst = max((o for o in self.over if o[1] == "P"), default=(0,))
        # no plane is away for longer than its program and 200 cycles; more if the core dies do not take a beat in every cycle
        most = 200 * 1000 // (1000 - self.cfg["cfg_nstall_pm"])
        assert self.worst[0] <= most, f"(cycles on top of a program, what, plane, until): {self.worst}, more than {most}"
