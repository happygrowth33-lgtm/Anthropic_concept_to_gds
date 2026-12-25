"""What the read path of an HBF channel must do, written from the specification (OCP HBF v0.7.0,
5.3.1, tables 8 and 12, 9.2) and from the contract with the core dies, not from the RTL.

The bench logs every command, every beat and every sense; Check() goes through the logs:
 - each command gets len+1 beats in order, RLAST on the last one, commands of one ID in order;
 - a plane keeps the last two pages that were asked for; anything else is one sense, in the
   order of the commands (exact if one port alone uses the plane);
 - data and status of a beat follow from the cells that this very sense read wrongly.
"""
from collections import defaultdict, deque

import numpy as np

MASK32 = 0xFFFFFFFF
_STEP = np.array([(j * 0x9E3779B9) & MASK32 for j in range(16)], dtype=np.uint32)
OK, ADDR, FIELD, UECC, CECC, RETRY, ERASED, DEAD, BLOCKED, PENDW = 0, 1, 3, 4, 5, 6, 7, 8, 9, 10
ZERO = "0" * 128


def pattern(page, beat):
    """64 bytes of a page that was never written in the simulation, as an integer."""
    w = np.uint32((page << 6) | beat) ^ _STEP
    return int.from_bytes(w.tobytes(), "little")


def piece(page, beat):
    """64 bytes of an unfinished write that have arrived, as the bench makes them."""
    return pattern(page, beat) ^ (1 << 512) - 1


def _hex(page, beat, cache={}):
    k = page << 6 | beat
    if k not in cache:
        if len(cache) > 300_000:
            cache.clear()
        cache[k] = f"{pattern(page, beat):0128x}"
    return cache[k]


def hash32(x, salt):
    h = (x * 0x9E3779B1 & MASK32) ^ (salt * 0x85EBCA77 & MASK32)
    h ^= h >> 15
    h = h * 0x2C1B3C6D & MASK32
    return h ^ h >> 12


# ---------------------------------------------------------------- the code, a third implementation
def _generator():
    alog, x = [], 1
    for _ in range(1023):
        alog.append(x)
        x = x << 1 ^ (0x409 if x & 0x200 else 0)
    log = {v: i for i, v in enumerate(alog)}
    g = 1
    done = set()
    for s in range(1, 12, 2):
        coset = {s * 2**k % 1023 for k in range(10)}
        if coset & done:
            continue
        done |= coset
        m = [1]                                         # minimal polynomial, lowest coefficient first
        for r in coset:
            m = [(alog[(log[a] + r) % 1023] if a else 0) ^ b for a, b in zip(m + [0], [0] + m)]
        assert set(m) <= {0, 1}
        m = sum(b << i for i, b in enumerate(m))
        p = 0
        for i in range(m.bit_length()):
            if m >> i & 1:
                p ^= g << i
        g = p
    assert g.bit_length() == 61
    return g


GEN = _generator()


def encode(data):
    """512 data bits -> the 576 cells of a word."""
    r = data << 60
    for i in range(571, 59, -1):
        if r >> i & 1:
            r ^= GEN << (i - 60)
    c = data | r << 512
    return c | (c.bit_count() & 1) << 572


# ---------------------------------------------------------------- logs
def tail(path, start):
    with open(path) as f:
        f.seek(start)
        yield from f


class Cmd:
    __slots__ = ("t", "port", "id", "addr", "len", "user", "beats", "n", "sense", "answer", "page", "beat", "stage", "fwd")

    def __init__(self, t, port, id, addr, len, user):
        self.t, self.port, self.id, self.addr, self.len, self.user = t, port, id, addr, len, user
        self.beats, self.sense, self.answer = [], None, None    # beats: (time, number on the port, resp, user, data)
        self.fwd = False                                        # answered from an unfinished write
        self.page, self.beat, self.stage = addr >> 12 & 0x7FFFFF, addr >> 6 & 63, user >> 6

    def status(self):
        return self.beats[-1][3] >> 2 & 15

    def got(self):
        """Code and detail of every beat."""
        return [(b[3] >> 2 & 15, b[3] >> 6) for b in self.beats]

    def __repr__(self):
        return (f"command t={self.t} port={self.port} id={self.id} page={self.page:#x} beat={self.beat} len={self.len} "
                f"user={self.user:#x}")


class Sense:
    __slots__ = ("t", "page", "lvl", "erased", "n", "mark", "bad", "alien", "final")

    def __init__(self, t, page, lvl):
        self.t, self.page, self.lvl = t, page, lvl

    def cells(self, erased, errs, errx, alien="0"):
        """Wrong cells of each word: among the 573 cells of the code, and among the markers. alien: words of another
        page; the decoder finds nothing wrong with them."""
        self.erased = erased
        e = [int(c, 16) for c in reversed(errs)]
        x = [int(c, 16) for c in reversed(errx)]
        self.n = [a if erased else a + (b & 1) for a, b in zip(e, x)]
        self.mark = [b >> 1 for b in x]
        self.bad = any(self.beat(i) == UECC for i in range(64))
        self.alien = int(alien, 16)
        assert self.bad or not self.alien, "a page with words of another one, and none that fails"

    def beat(self, i):
        if self.erased and self.n[i] <= 8 and self.mark[i] <= 1:
            return ERASED
        return UECC if self.erased or self.n[i] > 6 else OK


class Log:
    def __init__(self, work, start=(0, 0)):
        self.cmds, self.senses, self.r = [], [], [[] for _ in range(4)]
        self.other = defaultdict(list)
        self.writes = []
        wait = [defaultdict(deque) for _ in range(4)]
        for line in tail(f"{work}/rd.log", start[0]):
            f = line.split()
            k = f[0]
            if k == "R":
                t, p, i, last, resp, user = map(int, f[1:7])
                assert wait[p][i], f"beat for an ID that has no command: {line[:60]}"
                c = wait[p][i][0]
                c.beats.append((t, len(self.r[p]), resp, user, f[7]))
                self.r[p].append(t)
                assert last == (len(c.beats) == c.len + 1), f"RLAST wrong at beat {len(c.beats)} of {c}"
                if last:
                    wait[p][i].popleft()
            elif k == "A":
                c = Cmd(int(f[1]), int(f[2]), int(f[3]), int(f[4], 16), int(f[5]), int(f[6]))
                self.cmds.append(c)
                wait[c.port][c.id].append(c)
            elif k == "N":
                if f[3] == "0":
                    self.senses.append(Sense(int(f[1]), int(f[4]), int(f[5])))
                else:
                    self.writes.append(tuple(map(int, f[1:])))
            else:
                self.other[k].append(tuple(map(int, f[1:])))
        left = [c for w in wait for q in w.values() for c in q]
        assert not left, f"{len(left)} commands without an answer, first: {left[0]}"
        s = [ln.split() for ln in tail(f"{work}/nand.log", start[1]) if ln[0] == "S"]
        assert len(s) == len(self.senses)
        for a, f in zip(self.senses, s):
            assert (a.page, a.lvl) == (int(f[2]), int(f[3]))
            a.cells(f[4] == "1", *f[5:8])


class Check:
    """cfg: the settings of the run; written: {page: [64 integers]} for pages programmed in the
    simulation; shared: planes are used by several ports at a time, so their order is not known;
    severe: [from, to] of every spell of severe throttling; inv: (time, page) of every invalidation, (time, page,
    True) if it was for the whole block of the page."""

    def __init__(self, log, pl_lg, blk_lg, cfg, written=None, shared=False, severe=(), inv=()):
        self.log = log
        self.pl_lg, self.blk_lg, self.cfg = pl_lg, blk_lg, cfg
        self.written, self.severe = written or {}, severe
        self.tr = min(cfg["cfg_tr"], cfg["cfg_tr_blk"], cfg["cfg_tr_wl"]) if cfg["cfg_tr_wl"] else cfg["cfg_tr"]    # shortest sense
        self.stat = defaultdict(int)
        blk = lambda page: (page >> pl_lg + blk_lg, page & (1 << pl_lg) - 1)
        used = {c.page for c in log.cmds}
        self.inv = sorted((t, p) for t, page, *whole in inv for p in ([x for x in used if blk(x) == blk(page)] if whole else [page]))
        self.dead = {}                                      # block -> time it was given up
        if cfg["cfg_dead"]:
            for t, blk in log.other["U"]:
                self.dead.setdefault(blk, t)
        flash = []
        for c in self.log.cmds:
            code = self.early(c)
            if code is None:
                flash.append(c)
            else:
                self.same(c, [(code, 0)] * (c.len + 1))
        self.hooks()
        (self.loose if shared else self.exact)(flash)

    # -------------------------------------------------------- answers without the array
    def early(self, c):
        u = c.user
        if u & 0x3B or c.stage > self.cfg["cfg_max_lvl"] or c.beat + c.len > 63 or c.addr & 63:
            return FIELD
        if c.addr >> 35:
            return ADDR
        blocked = c.beats[0][3] >> 2 & 15 == BLOCKED
        # 9.2: 0x9 for commands on their way in, and nothing else later. One that waited for its ID or for a
        # place until the die had cooled down is served, but then no data can have come before that.
        assert not blocked or any(c.beats[0][0] > on and c.t < off + 10 for on, off in self.severe), f"{c}: refused without reason"
        assert blocked or not any(on + 5 < c.t < off and c.beats[0][0] < off for on, off in self.severe), \
            f"{c}: served in severe throttling"
        if blocked:
            assert c.beats[0][3] >> 6 == 1
            self.stat["blocked"] += 1
            for b in c.beats:
                assert b[2:] == (2, 1 << 6 | BLOCKED << 2, ZERO)
            c.sense = "blocked"
            return BLOCKED
        return None

    def hook(self, page):
        """retired, a write of the page is not finished, over the threshold, block, blank"""
        blk = (page >> self.pl_lg + self.blk_lg) << self.pl_lg | page & (1 << self.pl_lg) - 1
        g = self.cfg
        return (hash32(blk, 7) % 1000 < g["cfg_retired_pm"], hash32(page, 9) % 1000 < g["cfg_pend_pm"],
                hash32(blk, 8) % 1000 < g["cfg_over_pm"], blk, hash32(blk, 10) % 1000 < g["cfg_blank_pm"])

    def written_at(self, page):
        """When the unfinished write of a page ends."""
        end = self.cfg["cfg_pend_end"]
        return hash32(page, 11) % end if end else 1 << 60

    def pieces(self, c):
        """5.4.3: what a read of an unfinished write gets."""
        return [(OK if hash32(c.page << 6 | i, 12) % 1000 < self.cfg["cfg_there_pm"] else PENDW, 0)
                for i in range(c.beat, c.beat + c.len + 1)]

    def from_write(self, c):
        """Did the command get its data from the unfinished write? Right as long as that was under way; when it has
        ended in the meantime, the array is right, too."""
        t = self.written_at(c.page)
        if not self.hook(c.page)[1] or c.t > t:
            return False
        if c.beats[-1][0] < t:
            return True
        return c.got() == self.pieces(c) and all(b[4] == (f"{piece(c.page, c.beat + i):0128x}" if b[2] == 0 else ZERO)
                                                 for i, b in enumerate(c.beats))

    def given_up(self, c):
        """Is this the answer for a block that an earlier read has retired? For commands that were
        under way at that moment both answers are right, later ones must get 0x1."""
        t = self.dead.get(self.hook(c.page)[3])
        if t is None or c.beats[0][0] < t:
            return False
        return c.t > t + 40 or c.beats[0][3] >> 2 & 15 == ADDR

    def same(self, c, want):
        if c.sense == "blocked":
            return
        for i, ((code, info), (t, _, resp, user, data)) in enumerate(zip(want, c.beats)):
            beat = c.beat + i
            assert user == info << 6 | code << 2, \
                f"{c}: beat {i} has status {user >> 2 & 15:#x}/{user >> 6}, expected {code:#x}/{info}"
            valid = code in (OK, CECC)
            assert resp == (0 if valid else 2), c
            if valid:
                w = self.written.get(c.page)
                assert data == (f"{piece(c.page, beat):0128x}" if c.fwd else f"{w[beat]:0128x}" if w else _hex(c.page, beat)), \
                    f"{c}: wrong data at beat {i}"
                self.stat["pieces"] += c.fwd
            else:
                assert data == ZERO, f"{c}: invalid data shown at beat {i}"
            self.stat[code] += 1
        c.beats = [b[:4] for b in c.beats]

    def hooks(self):
        """Every sense is reported to the read counter, and looked up before; light throttling keeps
        them apart."""
        t, gap = sorted(s.t for s in self.log.senses), self.cfg["cfg_thr_gap"]
        assert all(b - a >= gap for a, b in zip(t, t[1:])), f"two senses less than {gap} cycles apart"
        blk = [self.hook(s.page)[3] for s in self.log.senses]
        ev = self.log.other["C"]
        assert sorted(b for _, b in ev) == sorted(blk), "read counter events do not match the senses"
        seen = defaultdict(list)
        for t, b, page in self.log.other["L"]:
            assert b == self.hook(page)[3], "look-up of the wrong block"
            seen[page].append(t)
        for s in self.log.senses:
            end = min(s.t, self.dead.get(self.hook(s.page)[3], s.t) + 2)
            assert any(t < end for t in seen[s.page]), "sense without a look-up, or in a block that has been given up"
            retired, pend, _, _, blank = self.hook(s.page)
            assert not (retired or blank or pend and s.t < self.written_at(s.page)), f"sense of a page that must not be read, {s.page:#x}"
        self.pages()

    def pages(self):
        """Every sense brings one page; what the decoders saw in it goes to the logs, and a word
        that is lost for good is reported once per page."""
        want, lost = [], []
        for s in self.log.senses:
            k = [s.beat(i) for i in range(64)]
            fixed = max((n for n, x in zip(s.n, k) if x == OK), default=0)
            want.append((s.page, s.lvl, fixed, int(s.bad), int(all(x == ERASED for x in k))))
            if s.bad and s.lvl >= self.cfg["cfg_max_lvl"]:
                lost.append(self.hook(s.page)[3])
        got = self.log.other["P"]
        assert sorted(x[1:] for x in got) == sorted(want), "page log does not match the senses: " \
            f"{sorted(set(x[1:] for x in got) ^ set(want))[:4]}"
        assert sorted(b for _, b in self.log.other["U"]) == sorted(lost), "lost pages not reported once each"

    def expect(self, c, s):
        """Status of the beats of command c that reads what sense s brought."""
        g, over = self.cfg, 1 if self.hook(c.page)[2] else 2
        if s.bad and s.lvl < g["cfg_max_lvl"]:                  # wrong level: no word of the page counts, also none that looks good
            self.stat["alien"] += (s.alien >> c.beat & (2 << c.len) - 1).bit_count()
            return [(RETRY, s.lvl + 1)] * (c.len + 1)
        out = []
        for i in range(c.beat, c.beat + c.len + 1):
            k = s.beat(i)
            if k == ERASED:
                out.append((ERASED, 0))
            elif k == OK:
                thr = g["cfg_cecc_thr"]
                # a block that has been read too often is told with good data, too (11.5)
                out.append((CECC, over) if thr < 7 and s.n[i] >= thr or over == 1 else (OK, 0))
            else:
                out.append((DEAD, 1) if g["cfg_dead"] else (UECC, over))
        return out

    # -------------------------------------------------------- planes used by one port at a time
    def exact(self, flash):
        mask = (1 << self.pl_lg) - 1
        senses, by_plane = defaultdict(list), defaultdict(list)
        for s in self.log.senses:
            senses[s.page & mask].append(s)
        for c in flash:
            by_plane[c.page & mask].append(c)
        assert not senses.keys() - by_plane.keys(), "sense on a plane that nobody asked for"
        for pl, cs in by_plane.items():
            assert self.log_one_port(cs), f"plane {pl} is used by several ports"
            for k, n in self.search(pl, cs, senses[pl]).items():
                self.stat[k] += n
        for c in flash:
            self.same(c, self.expect(c, c.sense[1]) if c.sense else c.answer)
        self.stat["senses"] = len(self.log.senses)

    def search(self, pl, cs, senses):
        """An invalidation may leave open which of two senses of the same page a command got: the one
        from before or the one after. As long as the status fits both, the older one is tried; where
        that leads nowhere, the last command that was left open got the newer one."""
        newer, first = set(), None
        for _ in range(1000):
            left_open = []
            try:
                return self.plane(pl, cs, deque(senses), newer, left_open)
            except AssertionError as err:
                first = first or err
                if not left_open:
                    break
                newer = {k for k in newer if k < left_open[-1]} | {left_open[-1]}
        raise first

    def plane(self, pl, cs, real, newer, left_open):
        """Goes through the commands of a plane in the order of asking, next to its senses."""
        stat = defaultdict(int)
        again = []                                          # die retry: entries that must be sensed once more
        inv = deque(x for x in self.inv if x[1] & (1 << self.pl_lg) - 1 == pl)

        def sense(c):
            """Next first sense of the plane; repeats of earlier pages may lie in between."""
            while True:
                assert real, f"plane {pl}: page {c.page:#x} was never sensed"
                s = real.popleft()
                if self.repeat(s, again):
                    stat["repeats"] += 1
                    continue
                assert (s.page, s.lvl) == (c.page, c.stage) and s.t > c.t, \
                    f"plane {pl}: sensed page {s.page:#x} stage {s.lvl} at {s.t}, expected {c.page:#x} stage {c.stage} for {c}"
                e = [c.page, s, [], s.t]                    # page, its last sense, its commands, time of the first sense
                if self.repeats(s):
                    again.append(e)
                return e

        def came(c, e):
            """Command c got its data from entry e."""
            last = self.ahead(real, again, e)[2]
            assert self.fits(c, last), f"{c}: status {c.got()[:3]}.. does not come from the sense at {last.t}"
            c.sense = e
            e[2].append(c)

        # A page that got an answer without data (0x1, 0xA) or whose block was given up may or may
        # not have pushed out another one; both are within the rules. So there are two lists, the
        # pages that must still be there and those that may be; they differ only after such a page
        # and after an invalidation.
        must, may = [], []                                  # the last two pages, older one first
        block = lambda page: page >> self.pl_lg + self.blk_lg
        for k, c in enumerate(cs):
            while inv and inv[0][0] < c.t:
                t, page = inv.popleft()
                # a copy that was sensed before is gone; one that was only asked for by then may be newer
                if any(b[0] == page and b[3] >= t for b in may):
                    must = [None if b and b[0] == page else b for b in must]
                else:
                    must, may = ([b for b in x if not b or b[0] != page] for x in (must, may))
            # an invalidation may have overtaken a command that was under way
            late = {page for t, page in inv if t < c.beats[0][0]}
            must = [None if b and b[0] in late else b for b in must]
            dead = self.given_up(c)
            gone = {b[0] for b in may if self.dead.get(self.hook(b[0])[3], 1 << 60) < c.beats[0][0]}
            must = [b if b and b[0] not in gone else None for b in must]
            may = [b for b in may if not (b[0] in gone and (c.t > self.dead[self.hook(b[0])[3]] + 40 or
                                                            dead and block(b[0]) == block(c.page)))]
            e = next((b for b in may if b[0] == c.page), None)
            # The host repeats it at a later stage: it has to be sensed again, or the host would never get any further. Only a
            # command from before the first answer may still get the same one. The base die goes on to the next stage by itself.
            again_h = e and c.stage > e[1].lvl and e[1].bad and not self.repeats(e[1]) \
                and not (c.t < min(x.beats[0][0] for x in e[2]) and self.fits(c, e[1]))
            if e and not again_h and not any(b is e for b in must):
                nxt, new, old = self.ahead(real, again, e)
                fits_new = nxt and (nxt.page, nxt.lvl) == (c.page, c.stage) and nxt.t > c.t and self.fits(c, new)
                if fits_new and (k in newer or not self.fits(c, old)):
                    e = None                                # it was not there any more
                else:                                       # it was: now that much is known, in the order of asking
                    if fits_new:
                        left_open.append(k)
                    must = ([b for b in may if b is e or any(b is x for x in must)] + [None])[:2]
            if e and not again_h:
                came(c, e)
                stat["hits"] += 1
                continue
            retired, pend, _, _, blank = self.hook(c.page)
            if not retired and not dead and self.from_write(c):
                c.sense, c.answer, c.fwd = None, self.pieces(c), True
                must = (must + [None])[-2:]
                continue
            if retired or dead or blank:
                c.sense, c.answer = None, [(ADDR if retired or dead else ERASED, 0)] * (c.len + 1)
                must = (must + [None])[-2:]
                continue
            must, may = ([b for b in x if not b or b[0] != c.page] for x in (must, may))
            known = must == may
            e = sense(c)
            if known and len(may) == 2:
                self.evicted(may[0], c, e[3])
            came(c, e)
            # a page that was looked for in the write path first is forgotten as soon as it has been delivered
            must, may = (must + [None if pend else e])[-2:], (may + [e])[-2 if known else -4:]
        while real:                                         # repeats of the last pages
            s = real.popleft()
            assert self.repeat(s, again), f"plane {pl}: page {s.page:#x} sensed for nobody at {s.t}"
            stat["repeats"] += 1
        assert not again, f"plane {pl}: no repeat for {[hex(x[0]) for x in again]}"
        return stat

    @staticmethod
    def log_one_port(cs):
        return len({c.port for c in cs}) == 1

    def repeats(self, s):
        return s.bad and not self.cfg["cfg_retry_host"] and s.lvl < self.cfg["cfg_max_lvl"]

    def repeat(self, s, again):
        """Is s the repeat that an entry waits for? It replaces the result of the sense before. A page
        may be there twice, once from before an invalidation; then the older one comes first."""
        k = next((k for k, e in enumerate(again) if e[0] == s.page and e[1].lvl + 1 == s.lvl), None)
        if k is None:
            return False
        e = again.pop(k)
        e[1] = s
        if self.repeats(s):
            again.append(e)
        return True

    def ahead(self, senses, again, e):
        """The next sense that is not a repeat, what its page brings in the end, and what e does."""
        copy = {id(x): x[:2] for x in again}
        old, todo, nxt, new = copy.get(id(e), e), list(copy.values()), None, [None, None]
        for s in senses:
            if not self.repeat(s, todo):
                x = [s.page, s]
                if nxt is None:
                    nxt, new = s, x
                if self.repeats(s):
                    todo.append(x)
            if nxt and not any(x is new or x is old for x in todo):
                break
        return nxt, new[1], old[1]

    def fits(self, c, s):
        return s.t + self.tr < c.beats[0][0] and self.expect(c, s) == c.got()

    def evicted(self, old, c, t):
        """5.3.1 rule 7: the third page of a plane is sensed after every beat asked of the older
        one has gone out. Four beats of a port may stand between page buffer and RREADY."""
        last = max(x.beats[-1][1] for x in old[2])
        gone = np.searchsorted(self.log.r[c.port], t)
        assert last < gone + 4, f"{c}: sensed at {t} while beats of page {old[0]:#x} were still to go"

    # -------------------------------------------------------- planes shared by several ports
    def loose(self, flash):
        by_page = defaultdict(list)
        for s in self.log.senses:
            by_page[s.page].append(s)
        users = defaultdict(int)
        for c in flash:
            retired, pend, _, _, blank = self.hook(c.page)
            retired = retired or self.given_up(c)
            if not retired and self.from_write(c):
                c.fwd = True
                self.same(c, self.pieces(c))
                continue
            if retired or blank:
                self.same(c, [(ADDR if retired else ERASED, 0)] * (c.len + 1))
                continue
            first = c.beats[0][0]
            rewritten = max((t for t, page in self.inv if page == c.page and t < c.t), default=0)
            can = [s for s in by_page[c.page] if s.t + self.tr < first and s.t > rewritten]
            new = [s.t for s in can if s.t < c.t - 200]
            can = [s for s in can if not new or s.t >= max(new)]
            fit = [s for s in can if self.expect(c, s) == c.got()]
            assert fit, f"{c}: status {c.got()} fits none of the senses at {[(s.t, s.lvl, s.n) for s in can]}"
            for s in fit:
                users[id(s)] += 1
            self.same(c, self.expect(c, fit[0]))
        if self.cfg["cfg_retry_host"]:
            for s in self.log.senses:
                assert any(c.page == s.page for c in flash), f"page {s.page:#x} sensed for nobody"
        self.stat["senses"] = len(self.log.senses)
        assert len(self.log.senses) <= len(flash) * (1 + self.cfg["cfg_max_lvl"])
