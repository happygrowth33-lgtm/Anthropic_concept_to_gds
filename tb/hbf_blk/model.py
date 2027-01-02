"""Reference for the block management, written from the table of states in the notes, not from the RTL.

It keeps two pictures side by side:
  tables   what map_t and phy_t must hold; every answer, event and table entry is compared with them
  data     what is really in the pages of the core dies (`nand`), and what the host must find under each address
           (`seen`). Whatever block a look-up names, the page in it must be the one the host expects, no page with
           data somebody can still see may be erased, and after a Secure Erase no old data may be left anywhere.
The second picture knows nothing of map entries: a mistake that is in the table of the notes itself shows up there.
"""
from collections import namedtuple

FREE, USED, BAD, TABLE = range(4)
ASK, OPEN, DONE, FAIL, ERFAIL = range(5)
SWAP, ERASE, CLEAR, LETGO = range(4)
EV_ERASE, EV_REFRESH, EV_RETIRE, EV_SPARE, EV_JOB = 3, 4, 5, 6, 10
NONE = 127                                  # a block of the host without a physical one
FULL = 0xFFFFF                              # end of the scale of a read counter
JUNK = "junk"                               # page that a program or an erase has left in no defined state

# What the host has set in BLKCFG. It may change at any time, a decision counts with what stands there in its cycle
Settings = namedtuple("Settings", "wls keep lost_limit rd_limit")


class Entry:
    """A block of the host."""
    __slots__ = ("blank", "failed", "retired", "over", "busy", "keep", "next", "phys", "old")

    def __init__(self, phys=0, **kw):
        self.blank, self.failed, self.retired, self.over, self.busy, self.keep, self.next, self.old = 1, 0, 0, 0, 0, 0, 0, 0
        self.phys = phys
        for k, v in kw.items():
            setattr(self, k, v)

    def pack(self):
        return (self.blank << 30 | self.failed << 29 | self.retired << 28 | self.over << 27 | self.busy << 26 | self.keep << 25 |
                self.next << 14 | self.phys << 7 | self.old)

    @staticmethod
    def unpack(v):
        return Entry(v >> 7 & 127, blank=v >> 30 & 1, failed=v >> 29 & 1, retired=v >> 28 & 1, over=v >> 27 & 1, busy=v >> 26 & 1,
                     keep=v >> 25 & 1, next=v >> 14 & 2047, old=v & 127)

    def __repr__(self):
        return "<" + " ".join(f"{k}={getattr(self, k)}" for k in self.__slots__ if getattr(self, k) or k == "phys") + ">"

    def empty(self, **kw):
        """Nothing in it any more; the physical block stays with it."""
        self.__init__(self.phys, **kw)


class Phy:
    __slots__ = ("state", "lost", "pec", "reads")

    def __init__(self, state=FREE, lost=0, pec=0, reads=0):
        self.state, self.lost, self.pec, self.reads = state, lost, pec, reads

    def pack(self):
        return self.state << 38 | self.lost << 36 | self.pec << 20 | self.reads

    @staticmethod
    def unpack(v):
        return Phy(v >> 38 & 3, v >> 36 & 3, v >> 20 & 0xFFFF, v & 0xFFFFF)

    def __repr__(self):
        return f"<{('free', 'used', 'bad', 'table')[self.state]} lost={self.lost} pec={self.pec} reads={self.reads}>"


class Wrong(AssertionError):
    pass


def need(ok, *what):
    if not ok:
        raise Wrong(" ".join(str(w) for w in what))


class Model:
    def __init__(self, pl, blk, lb, spares, zb=1):
        self.pl, self.blk, self.lb, self.zb = pl, blk, lb, zb
        self.NP, self.NB, self.NX, self.PAGES = 1 << pl, 1 << lb, (1 << lb) + spares, 1 << blk
        self.zones = 1 << lb - zb
        self.at = {}                        # settings at the moments of the step that is looked at: "choice" of a block for page 0,
                                            # "entry" into the table, "drop" of the block of the entry and of its old one
        self.leaving = []                   # blocks that nobody needs any more; what becomes of them is decided one cycle later each
        self.e = {(b, p): Entry(b) for p in range(self.NP) for b in range(self.NB)}
        self.f = [[Phy(FREE if n < self.NX else TABLE) for n in range(self.NX + 1)] for p in range(self.NP)]
        self.op = [None] * self.NP          # page 0 on its way: (block, new physical block)
        self.fly = [None] * self.NP         # Secure Erase: physical block that is being erased
        self.noted = [None] * self.NP       # (physical block, page) of the last lost page that was counted
        self.empty = [set() for _ in range(self.NP)]        # blocks that a Secure Erase has emptied and nobody has used since
        self.events = []
        self.nand = [[[None] * self.PAGES for _ in range(self.NX + 1)] for _ in range(self.NP)]     # None: erased
        self.seen = {k: [None] * self.PAGES for k in self.e}
        self.base = {k: None for k in self.e}   # KEEP: contents from before the rewrite
        self.tag = 0
        self.job_e = None                   # Secure Erase
        self.job_s = None                   # swap, clear
        self.ib = []                        # blocks whose contents are gone, for the write path
        self.dirty = 0                      # blocks that became bad or retired
        self.strict = True                  # questions in a wrong order are a mistake of the test
        self.count = {}                     # how often each row of the table was used

    def did(self, what):
        self.count[what] = self.count.get(what, 0) + 1

    # ---------------------------------------------------------------- facts that follow from the tables
    def spare(self, p):
        return sum(x.state in (FREE, USED) for x in self.f[p][:self.NX]) - sum(not self.e[b, p].retired for b in range(self.NB))

    @staticmethod
    def weak(x, limit):
        return limit and x.lost >= limit

    def healthy(self, p, n, limit):
        return n < self.NX and self.f[p][n].state == USED and not self.weak(self.f[p][n], limit) and self.fly[p] != n

    def opening(self, b, p):
        return self.op[p] is not None and self.op[p][0] == b

    def flags(self, b, p):
        e = self.e[b, p]
        return e.retired, e.over, e.blank

    def where(self, b, p, g):
        e = self.e[b, p]
        return e.old if e.keep and g >= e.next else e.phys

    def stats(self):
        good = [x for p in range(self.NP) for x in self.f[p][:self.NX] if x.state in (FREE, USED)]
        every = [x for p in range(self.NP) for x in self.f[p][:self.NX]]
        s = sum(x.pec for x in good)
        return dict(st_pec_sum=s, st_avg=s // len(good) if good else 0, st_retired=sum(e.retired for e in self.e.values()),
                    st_bad=sum(x.state == BAD for p in range(self.NP) for x in self.f[p]),
                    st_spare_min=min(7, max(0, min(self.spare(p) for p in range(self.NP)))), st_pec_max=max(x.pec for x in every))

    # ---------------------------------------------------------------- data
    def visible(self, p, but=None):
        """Data of this plane that the host can still read."""
        return {t for b in range(self.NB) if b != but and not (self.e[b, p].blank or self.e[b, p].retired) for t in self.seen[b, p] if t not in (None, JUNK)}

    def wipe(self, p, n, left=JUNK):
        lost = self.visible(p) & set(self.nand[p][n])
        need(not lost, f"plane {p}: physical block {n} is erased, but the host can still read {sorted(lost)[:3]} in it")
        self.nand[p][n] = [left] * self.PAGES

    def check_page(self, b, p, g, n):
        """The page that a look-up leads to must be the one that the host expects."""
        e = self.e[b, p]
        if e.blank or e.retired:
            return
        want = self.seen[b, p][g]
        need(n <= self.NX, f"block {b}.{p}, page {g}: physical block {n} does not exist")
        got = self.nand[p][n][g]
        need(want == JUNK or got == want, f"block {b}.{p}, page {g}: physical block {n} holds {got}, the host expects {want};", e)

    # ---------------------------------------------------------------- physical blocks
    def event(self, kind, code, info, phys, b, p):
        self.events.append((kind, code, info, phys, b << self.blk + self.pl | p))

    def bad(self, p, n):
        """A block is given up for good."""
        if n < self.NX and self.f[p][n].state != BAD:
            before = self.spare(p)
            self.f[p][n].state = BAD
            self.dirty += 1
            if before == 1:
                self.event(EV_SPARE, 0, 0, n, 0, p)

    def release(self, p, n):
        self.leaving.append((p, n))

    def leave(self, limit):
        """The next one of `leaving` is free, or bad if too many of its pages were lost."""
        if not self.leaving:
            return
        p, n = self.leaving.pop(0)
        if n >= self.NX or self.f[p][n].state == BAD:
            return
        if limit != self.at["entry"].lost_limit:
            self.did("settings change between an entry and a release")
        if self.weak(self.f[p][n], limit):
            self.did("weak block released")
            self.bad(p, n)
        else:
            self.f[p][n].state = FREE

    def take(self, p, n):
        x = self.f[p][n]
        x.state = USED
        x.pec = min(x.pec + 1, 0xFFFF)
        self.empty[p].discard(n)
        self.forget(p, n)

    def forget(self, p, n):
        """New contents, or the host says so: a page that is lost in this block counts, even if it was the last one."""
        if self.noted[p] and self.noted[p][0] == n:
            self.noted[p] = None

    # ---------------------------------------------------------------- write path
    def misuse(self, op, b, p, g):
        """What must not happen between hbf_blk and the write path; the answer, or None if all is well."""
        e = self.e[b, p]
        if op == ASK or e.retired:
            return None
        if e.busy == (op == OPEN):          # a page is open already, or none is
            return [6, 1]
        if op == OPEN and g == 0 and self.op[p] is not None:
            e.failed = 1                    # as with every page 0 that is not taken
            return [4, 0]
        return None

    def wb(self, op, b, p, g, ans):
        status, info, phys, erase, nxt = ans
        e = self.e[b, p]
        is0 = f"{'ASK OPEN DONE FAIL ERFAIL'.split()[op]} {'0' if g == 0 else 'p'}"
        want = [0, 0]
        wrong = self.misuse(op, b, p, g)
        if wrong:
            need(not self.strict, f"bench: {is0} of block {b}.{p};", e, self.op[p])
            want = wrong
            is0 += ", out of order"
        elif op == ASK:
            if e.retired:
                want = [1, 0]
            elif e.failed and not self.opening(b, p) and g:
                want = [6, 2]
            else:
                need(status != 0 or nxt == (0 if e.failed or self.opening(b, p) else e.next), "ASK: next", nxt, e)
        elif op == OPEN and g:
            if e.retired:
                want = [1, 0]
            elif e.failed:
                want = [6, 2]
            elif e.blank or g != e.next:
                want = [6, 1]
            else:
                need(status != 0 or (phys == e.phys and not erase), f"OPEN of page {g}: phys {phys} erase {erase};", e)
                need(self.nand[p][e.phys][g] is None and all(x is not None for x in self.nand[p][e.phys][:g]),
                     f"block {b}.{p}: page {g} of physical block {e.phys} is not the next one to be programmed", self.nand[p][e.phys])
                e.busy = 1
        elif op == OPEN:
            if e.retired:
                want = [1, 0]
            else:
                want = self.choose(b, p, ans)
        elif op == DONE and g:
            e.busy = 0
            self.program(b, p, g, e.phys)
            e.next = g + 1
            if g == self.PAGES - 1 and e.keep:
                self.did("rewrite complete, old block released")
                old, e.keep, e.old, e.over = e.old, 0, 0, 0
                self.release(p, old)
        elif op == DONE:
            self.done0(b, p)
        elif op == FAIL or op == ERFAIL:
            if self.opening(b, p) and g == 0:
                target, self.op[p] = self.op[p][1], None
            else:
                target = e.phys
            self.nand[p][target] = self.nand[p][target][:g] + [JUNK] * (self.PAGES - g) if g else [JUNK] * self.PAGES
            self.bad(p, target)
            if op == FAIL:
                want = [7, 0]
                e.busy, e.failed = 0, 1
                if g and not e.keep:
                    self.seen[b, p][g:] = [JUNK] * (self.PAGES - g)
            else:
                want = self.choose(b, p, ans)
        need([status, info] == want, f"{is0} of block {b}.{p}: status {status}/{info} instead of {want[0]}/{want[1]};", e)
        self.did(f"{is0}: {status:x}.{info}")

    def choose(self, b, p, ans):
        """Page 0: a physical block for it."""
        _, _, phys, erase, _ = ans
        e, f, now, entry = self.e[b, p], self.f[p], self.at["choice"], self.at["entry"]
        kept = now.keep and not e.blank             # there is something to be kept readable
        told = entry.keep and not e.blank           # the log hears of contents that go although KEEP is on
        if now[:3] != entry[:3]:
            self.did("settings change between a choice and its entry")
        mine = e.phys if self.healthy(p, e.phys, now.lost_limit) else None
        old = e.old if e.keep and self.healthy(p, e.old, now.lost_limit) else None
        free = [n for n in range(self.NX) if f[n].state == FREE and n != self.fly[p]]
        low = min((f[n].pec for n in free), default=None)
        here = None
        if now.wls == 2 and not kept and (mine is not None or old is not None):
            here = mine if mine is not None else old
            self.did("in place, the host levels")
        elif e.blank and mine is not None and (not free or f[mine].pec <= low):
            here = mine
            self.did("in place, nothing in it")
        elif free:
            need(ans[0] == 0 and phys in free and f[phys].pec == low, f"block {b}.{p} goes to {phys}; free with {low} cycles:",
                 [n for n in free if f[n].pec == low], f)
            self.did("moves to a free block" + (", KEEP" if kept else "") + (", second try" if e.keep else ""))
            self.op[p] = (b, phys)
        elif old is not None:
            need(phys == old, f"block {b}.{p} goes to {phys} instead of its old block {old}")
            self.did("moves to its own old block")
            if told:
                self.event(EV_SPARE, 1, 0, old, b, p)
            self.seen[b, p][e.next:] = [None if not e.failed else JUNK] * (self.PAGES - e.next)
            e.keep, e.old = 0, 0
            self.op[p] = (b, old)
        elif mine is not None:
            here = mine
            self.did("in place, no free block" + (", KEEP" if kept else ""))
        else:
            for n, then in zip([e.phys] + [e.old] * e.keep, self.at["drop"]):
                if n < self.NX and f[n].state == USED and self.fly[p] != n and self.weak(f[n], then.lost_limit):
                    self.did("weak block given up")
                    self.bad(p, n)
            if self.spare(p) < 0 and self.fly[p] != e.phys:
                self.event(EV_RETIRE, 8, 1, e.phys, b, p)
                for n in [e.phys] + [e.old] * e.keep:
                    self.release(p, n)
                e.empty(retired=1)
                self.dirty += 1
                self.did("retired at a write")
                return [8, 1]
            e.busy, e.failed = 0, 1
            self.did("no block at the moment")
            return [4, 0]
        if here is not None:
            need(phys == here, f"block {b}.{p} goes to {phys} instead of staying in {here}")
            if told:
                self.event(EV_SPARE, 1, 0, here, b, p)
            for n in [e.phys] + [e.old] * e.keep:
                if n != here:
                    self.release(p, n)
            e.empty(busy=1)
            e.phys = here
        need(erase, "page 0 without an erase")
        self.take(p, phys)
        e.busy = 1
        self.wipe(p, phys)
        return [0, 0]

    def program(self, b, p, g, n):
        self.tag += 1
        t = (self.tag, b, p, g)
        self.nand[p][n][g] = t
        self.seen[b, p][g] = t

    def done0(self, b, p):
        e = self.e[b, p]
        if self.opening(b, p):
            n, self.op[p] = self.op[p][1], None
            kept = self.at["entry"].keep and not e.blank
            if kept:
                old = e.old if e.keep else e.phys
                if not e.keep:
                    self.base[b, p] = self.seen[b, p]
            else:
                old = None
            for m in [e.phys] + [e.old] * e.keep:
                if m != old:
                    self.release(p, m)
            over = e.over if kept else 0
            self.seen[b, p] = [None] + (self.base[b, p][1:] if kept else [None] * (self.PAGES - 1))
            e.__init__(n, blank=0, next=1, over=over, keep=int(kept), old=old if kept else 0)
        else:
            n = e.phys
            self.seen[b, p] = [None] * self.PAGES
            e.__init__(n, blank=0, next=1)
        self.f[p][n].reads = 0
        self.nand[p][n] = [None] * self.PAGES
        self.program(b, p, 0, n)

    # ---------------------------------------------------------------- reads
    def lost(self, b, p, g):
        """A page was lost: one more for the block it was read from, unless that is to say the same thing twice."""
        e, n = self.e[b, p], self.where(b, p, g)
        if n >= self.NX or e.blank or e.over or self.f[p][n].state != USED:
            self.did("lost page, the block is not to blame, or bad anyway")
        elif self.noted[p] == (n, g):
            self.did("lost page once more")
        else:
            self.noted[p] = (n, g)
            self.f[p][n].lost = min(3, self.f[p][n].lost + 1)
            self.did("lost page counted" + (", old block of a rewrite" if n == e.old and e.keep else ""))

    def read(self, p, n):
        """One more, and at the end of the scale round in the last 64 values."""
        x = self.f[p][n]
        x.reads = x.reads + 1 if x.reads < FULL else FULL - 63

    def too_often(self, b, p, n, limit):
        e = self.e[b, p]
        need(self.f[p][n].reads > limit, f"block {b}.{p}: reported with {self.f[p][n].reads} reads")
        if not e.retired and not e.blank and not e.over and (n == e.phys or (e.keep and n == e.old)):
            e.over = 1
            self.event(EV_REFRESH, 5, 1, n, b, p)
            self.did("read too often")
        elif not e.over:
            self.did("read too often, the block has moved on")

    # ---------------------------------------------------------------- jobs
    def zone_blocks(self, zones):
        return {(b, p) for (b, p) in self.e if zones >> (b >> self.zb) & 1}

    def start(self, op, a, b, zones):
        if op == ERASE:
            need(self.job_e is None, "second Secure Erase taken")
            wrong = zones >> self.zones
            self.job_e = dict(todo=set() if wrong else self.zone_blocks(zones), wrong=wrong, tag=self.tag, blocks=self.zone_blocks(zones),
                              erased=set(), err=0, stopped=False)
        else:
            need(self.job_s is None, "second job taken")
            need(self.job_e is None or not self.job_e["todo"], "job taken in the first part of a Secure Erase")
            if op == SWAP:
                wrong = a >= self.zones or b >= self.zones or a == b
                todo = {(i, p) for p in range(self.NP) for i in range(1 << self.zb)}
            else:
                wrong = zones >> self.zones
                todo = self.zone_blocks(zones)
            self.job_s = dict(op=op, a=a, b=b, todo=set() if wrong else todo, wrong=wrong)

    def swap(self, b1, b2, p, second):
        """One of the two blocks: from now on it holds nothing, in the physical block of the other one."""
        j = self.job_s
        need(j and j["op"] == SWAP, "swap without a job")
        if not second:
            i = b1 - (j["a"] << self.zb)
            need((i, p) in j["todo"], f"swap of block {b1}.{p}")
            need(b2 == (j["b"] << self.zb) + i, f"swap of {b1} and {b2}")
            e1, e2 = self.e[b1, p], self.e[b2, p]
            need(e1.retired or not e1.busy, "swap of a busy block", e1)
            need(e2.retired or not e2.busy, "swap of a busy block", e2)
            whole = not (e1.retired or e2.retired)
            j["next"] = [(b1, e2.phys if whole else e1.phys), (b2, e1.phys if whole else e2.phys)]
            self.did("swapped" if whole else "swap with a retired block" if e1.retired != e2.retired else "swap of two retired blocks")
        else:
            j["todo"].remove((b2 - (j["a"] << self.zb), p))
        b, n = j["next"][second]
        need(b == b1, f"swap goes on with block {b1}")
        e = self.e[b, p]
        if not e.retired:
            if e.keep:
                self.release(p, e.old)
                self.did("swap ends a rewrite")
            e.empty()
            e.phys = n
            self.ib.append((b, p))

    def let_go(self, b, p):
        """The rewrite ends here, nothing is behind `next`."""
        j, e = self.job_s, self.e[b, p]
        need(j and j["op"] == LETGO and (b, p) in j["todo"], "AD_FREE without a job")
        need(not e.busy and e.keep and not e.retired, "AD_FREE of", e)
        j["todo"].remove((b, p))
        old, e.keep, e.old, e.over = e.old, 0, 0, 0
        self.seen[b, p] = self.seen[b, p][:e.next] + [self.nand[p][e.phys][g] for g in range(e.next, self.PAGES)]
        self.release(p, old)
        self.ib.append((b, p))
        self.did("rewrite ended by the host" + (", failed" if e.failed else ""))

    def pass_over(self, kind, b, b2, p):
        """A job looks at a block and does nothing: has to wait, or has nothing to do."""
        e = self.e[b, p]
        busy = e.busy and not e.retired
        if kind == "K_SWAP":
            e2 = self.e[b2, p]
            need(busy or (e2.busy and not e2.retired), "swap stops without a reason", e, e2)
            self.did("swap waits for a program")
        elif kind == "K_MARK":
            if e.retired:
                self.job_e["todo"].remove((b, p))
            need(e.retired or busy, "Secure Erase stops without a reason", e)
            self.did("erase waits for a program" if busy else "nothing to erase, retired")
        else:
            idle = e.retired or (kind == "K_FREE" and not e.keep)
            if idle:
                self.job_s["todo"].remove((b, p))
            need(idle or (busy and kind == "K_FREE"), f"{kind} stops without a reason", e)
            self.did(f"{kind}: " + ("nothing to do" if idle else "waits for a program"))

    def clear(self, b, p, second):
        """One physical block per step: with KEEP the old one comes in a step of its own, and a reset may come between the two."""
        j, e = self.job_s, self.e[b, p]
        need(j and j["op"] == CLEAR and (b, p) in j["todo"], "clear without a job")
        need(not e.retired, "clear of a retired block")
        need(e.keep or not second, "clear of an old block that is not there")
        n = e.old if second else e.phys
        if n < self.NX:
            self.f[p][n].lost = 0
        if not second:                          # the first step forgets the last lost page for both
            for n in [e.phys] + [e.old] * e.keep:
                self.forget(p, n)
        if second or not e.keep:
            j["todo"].remove((b, p))

    def mark(self, b, p):
        j, e = self.job_e, self.e[b, p]
        need(j and (b, p) in j["todo"], f"block {b}.{p} marked, but it is not (any more) to be erased")
        need(not e.busy and not e.retired, "Secure Erase of", e)
        j["todo"].remove((b, p))
        self.did("marked" + (", rewrite with KEEP" if e.keep else "") + (", failed" if e.failed else ""))
        old = e.old if e.keep else None
        e.empty()
        if old is not None:
            self.release(p, old)
        self.ib.append((b, p))

    def erase(self, p, n):
        """er_*: this block goes to be erased."""
        j, x = self.job_e, self.f[p][n]
        need(j and not j["todo"], "erase before every block is marked")
        need(not j["wrong"], "erase for a zone that does not exist")
        need(n < self.NX and self.fly[p] is None, f"plane {p}: second erase")
        need((p, n) not in j["erased"], f"plane {p}: block {n} erased twice")
        need(n not in self.empty[p], f"plane {p}: block {n} is empty already")
        owner = [b for b in range(self.NB) if n in (self.e[b, p].phys, self.e[b, p].old if self.e[b, p].keep else None) and not self.e[b, p].retired]
        need(x.state != BAD or x.pec, f"plane {p}: block {n} is bad from the factory and must not be touched")
        # busy without contents: its page 0 is on the way, into this block or, if `op` says so, into another one; then this one is nobody's
        need(x.state == BAD or all(self.e[b, p].blank and (self.opening(b, p) or not self.e[b, p].busy) for b in owner),
             f"plane {p}: block {n} in use is erased")
        need(self.op[p] is None or self.op[p][1] != n, f"plane {p}: block {n} is waiting for its page 0")
        self.wipe(p, n)
        x.pec = min(x.pec + 1, 0xFFFF)
        self.fly[p] = n
        j["erased"].add((p, n))

    def erased(self, p, fail):
        n, j, x = self.fly[p], self.job_e, None
        self.fly[p] = None
        x = self.f[p][n]
        if fail:
            self.event(EV_ERASE, 3 if x.state == BAD else 2, 0, n, 0, p)
            j["err"] = 2 if x.state != BAD or j["err"] == 2 else 3
            self.did("erase of a job failed" + (", bad before" if x.state == BAD else ""))
            self.bad(p, n)
            j.setdefault("dirty", set()).add((p, n))
        else:
            self.nand[p][n] = [None] * self.PAGES
            self.empty[p].add(n)
            x.reads = 0
            self.did("erased by a job")

    def stop(self):
        """ad_stop = 1: a Secure Erase goes on to the end of its first part only."""
        if self.job_e and not self.job_e["todo"]:
            self.job_e["stopped"] = True

    def finish(self, op, status, left):
        if op == ERASE:
            j, self.job_e = self.job_e, None
            need(j and not j["todo"] and all(f is None for f in self.fly), "Secure Erase ends too early", j)
            short = status == 4 and j["stopped"] and left
            need(short or status == (1 if j["wrong"] else j["err"]), f"Secure Erase: status {status}", j["err"])
            if j["wrong"]:
                return
            self.event(EV_JOB, status, 0, 0, 0, 0)
            if short:
                self.did("Secure Erase cut short")
                return
            need(left == 0, f"{left} blocks left at the end of a Secure Erase")
            for p in range(self.NP):                # nothing written there before is left anywhere
                for n in range(self.NX):
                    old = [t for t in self.nand[p][n] if isinstance(t, tuple) and t[0] <= j["tag"] and (t[1], p) in j["blocks"]]
                    need(not old or (p, n) in j.get("dirty", ()), f"plane {p}, block {n}: data from before the Secure Erase: {old[:2]}", self.f[p][n])
            self.did("Secure Erase")
        else:
            j, self.job_s = self.job_s, None
            need(j and j["op"] == op and not j["todo"], f"job {op} ends too early", j)
            need(status == (1 if j["wrong"] else 0), f"job {op}: status {status}")
            self.did(f"job {op}: status {status}")

    # ---------------------------------------------------------------- reset without loss of power
    def cut(self):
        """A reset: what was under way stops half way."""
        self.job_e = self.job_s = None
        self.leaving = []
        for p in range(self.NP):
            for b in range(self.NB):
                e = self.e[b, p]
                if e.busy and not e.blank and not e.retired and not self.opening(b, p):
                    if self.nand[p][e.phys][e.next] is None:
                        self.nand[p][e.phys][e.next] = JUNK     # may be programmed or not
                    if not e.keep:
                        self.seen[b, p][e.next] = JUNK
            for n in (self.op[p] and self.op[p][1], self.fly[p]):
                if n is not None:
                    self.nand[p][n] = [JUNK] * self.PAGES
            self.op[p] = self.fly[p] = None

    def walk(self, limit):
        """What the walk makes of the tables."""
        for p in range(self.NP):
            self.empty[p].clear()                   # these two are not in the tables that are kept
            self.noted[p] = None
            refs = set()
            for b in range(self.NB):
                e = self.e[b, p]
                if e.retired:
                    e.empty(retired=1)
                    continue
                e.failed |= e.busy
                e.busy = 0
                if e.phys >= self.NX or e.phys in refs:
                    e.empty(failed=1)
                    e.phys = NONE
                    self.did("walk: block without a physical one")
                    continue
                if e.blank:
                    e.empty(failed=e.failed)
                elif e.keep and (e.old >= self.NX or e.old in refs or e.old == e.phys):
                    e.keep = e.old = 0
                    self.did("walk: old block belongs to somebody else")
                if not e.keep:
                    e.old = 0
                refs |= {e.phys} | ({e.old} if e.keep else set())
            for n in range(self.NX):
                x = self.f[p][n]
                if x.state != BAD:
                    x.state = USED if n in refs else BAD if self.weak(x, limit) else FREE
        self.events, self.ib, self.dirty = [], [], 0

    def invariants(self):
        for p in range(self.NP):
            named = []
            for b in range(self.NB):
                e = self.e[b, p]
                if not e.retired:
                    named += [n for n in [e.phys] + [e.old] * e.keep if n != NONE]
            if self.op[p]:
                named.append(self.op[p][1])
            need(len(named) == len(set(named)), f"plane {p}: a block belongs to two", named)
            for n in range(self.NX):
                need((self.f[p][n].state == USED) <= (n in named) and (n not in named or self.f[p][n].state != FREE), f"plane {p}, block {n}", self.f[p][n], named)
