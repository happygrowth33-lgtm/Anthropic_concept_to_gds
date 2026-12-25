"""What the host of a channel may see: a model of the memory outside the design, and the check of a log against it.

Everything is said with times. A page has a history of contents (class Was); each of them could be seen from `first`
on, at the earliest, and by reads accepted until `last`, at the latest. A write that is under way (class Unit) can be
seen, too: pieces that have arrived with their data, the others as 0xA (5.4.3 of the specification). A beat of a read
that was accepted at t0 and delivered at t1 has to show something that was possible in between.

Order of a read behind a write to its page (hbf_route.sv): at the port of the write it holds from the cycle in which the
write command was accepted; between two ports only from the answer to the write on, as in AXI. So `last` counts per port.
"""
from collections import defaultdict, deque

OK, ADDR, BUSY, FIELD, UECC, CECC, RETRY, ERASED, RETIRED, SEVERE, PENDW = range(11)       # RUSER[5:2], table 12
W_OVER, W_FIELD, W_MANY, W_TIME, W_ORDER, W_PROG, W_SPARE, W_SEVERE, W_VENDOR = 2, 3, 4, 5, 6, 7, 8, 9, 13   # BUSER[5:2]
FAR = 1 << 60
ZERO = "0" * 128
SETTLE = 200        # from the arrival of data to the buffer from which reads get them
DENY = 256          # so long a read waits in hbf_route behind write commands of its port to the same page
LEAVE = 60          # hbf_wr_dir takes a command every 7 cycles, the ports in turn; two of a port stand in its queue


class Read:
    """One read command; `beats` = [(time, last, resp, info, status, data)]. want: status or (status, info) of every beat,
    without it the memory says what is right; some: (status, info) that at least one beat has to show, the others are right."""
    __slots__ = "p", "id", "addr", "len", "user", "gap", "t", "beats", "want", "some"

    def __init__(self, p, id, addr, len=0, user=0, gap=0, want=None, some=None):
        self.p, self.id, self.addr, self.len, self.user, self.gap = p, id, addr, len, user, gap
        self.t, self.beats, self.want, self.some = None, [], want, some


class Write:
    """One write command with its data (hexadecimal, 128 digits per beat); `unit` is the page it belongs to."""
    __slots__ = "p", "id", "addr", "len", "user", "gap", "data", "gaps", "unit", "t", "d", "end", "resp", "info", "status"

    def __init__(self, p, id, addr, data, user=0, gap=0, gaps=None, unit=None):
        self.p, self.id, self.addr, self.len, self.user, self.gap = p, id, addr, len(data) - 1, user, gap
        self.data, self.gaps, self.unit = data, gaps, unit
        self.t, self.d, self.end, self.resp, self.info, self.status = None, [], None, None, None, None


class Unit:
    """A page that the host writes, in as many commands as it likes. want: the answer, if it is not 0x0."""
    def __init__(self, page, data, want=None):
        self.page, self.data, self.cmds, self.want = page, data, [], want
        self.again = None                                       # an earlier try whose fate the host does not know
        self.number = None                                      # for the players of the bench, which count the open pages

    def settle(self):
        """Times and status, once the log has been read."""
        begun = [c for c in self.cmds if c.t is not None]
        self.t0 = min((c.t for c in begun), default=None)
        self.came = {}                                          # beat -> time of arrival
        for c in begun:
            for i, t in enumerate(c.d):
                self.came.setdefault((c.addr >> 6 & 63) + i, t)
        self.full = max(self.came.values()) if len(self.came) == 64 else None
        ends = [c.end for c in begun if c.end is not None]
        self.end = max(ends) if begun and len(ends) == len(begun) else None      # the host knows: only then it is over
        self.first_end = min(ends, default=None)
        self.begun = [min((c.t for c in begun if c.p == p), default=None) for p in range(4)]     # first command at each port
        self.status = {(c.status, c.info) for c in begun if c.status is not None}

    def held(self, p, t0, t1):
        """hbf_route compares pages, not beats: a read waits while a write command for its page stands in the queue of its port, and is
        refused as a whole after DENY cycles, also where the data have come. One command may stand there for long, because the host has
        not sent the data of those in front of it, or one follows the other. Seen from outside, a command has left the queue at the
        latest LEAVE cycles after its own first beat was taken."""
        since, till = 0, -1
        for c in sorted((c for c in self.cmds if c.p == p and c.t is not None and c.t < t1), key=lambda c: c.t):
            leaves = min(t1, c.d[0] + LEAVE if c.d else FAR)
            if leaves < t0:
                continue
            if c.t > till + 1:
                since = max(c.t, t0)
            till = max(till, leaves)
            if till - since >= DENY:
                return True
        return False

    def known(self):
        """From when on a read has to see this page: per port, see above."""
        return [self.end if t is None else t for t in self.begun]


class Was:
    """Contents of a page for a while. what: a list of 64 beats, "blank", "gone" (retired) or "noise" (a page whose
    program failed or was cut short: every status that says so is fine, data only if they are `data`)."""
    __slots__ = "what", "first", "last", "data"

    def __init__(self, what, first, data=None):
        self.what, self.first, self.last, self.data = what, first, [FAR] * 4, data

    def until(self, last):
        """Reads that are accepted later do not see it any more; last: one time or one per port."""
        last = last if isinstance(last, list) else [last] * 4
        self.last = [min(a, max(b, self.first)) for a, b in zip(self.last, last)]

    def __repr__(self):
        what = self.what if isinstance(self.what, str) else f"data {self.what[0][:8]}"
        return f"<{what} {self.first}..{'' if self.last == [FAR] * 4 else self.last}>"


class Block:
    def __init__(self):
        self.now, self.next, self.old, self.failed = {}, 0, None, False     # old: contents before a rewrite with KEEP


class Memory:
    def __init__(self, pl_lg, blk_lg, lb_w):
        self.pl, self.bl, self.lb = pl_lg, blk_lg, lb_w
        self.pages = 1 << blk_lg
        self.keep = False
        self.was = defaultdict(lambda: [Was("blank", 0)])
        self.block = defaultdict(Block)
        self.open = defaultdict(list)                           # page -> units, in the order of their first command
        self.settled = 0                                        # the longest time that data had come and were still answered with 0xA

    def split(self, page):
        """page of the channel -> block of the host, page of the block"""
        return (page >> self.pl + self.bl) << self.pl | page & (1 << self.pl) - 1, page >> self.pl & self.pages - 1

    def join(self, block, n):
        return (block >> self.pl) << self.pl + self.bl | n << self.pl | block & (1 << self.pl) - 1

    def set(self, page, what, first, last, data=None):
        """From `first` on at the earliest, for every read that is accepted after `last` (one time or one per port)."""
        h = self.was[page]
        if h[-1].what is what or h[-1].what == what and isinstance(what, str):
            return
        for w in h:
            w.until(last)
        h.append(Was(what, first, data))

    def show(self, block, n, first, last):
        b = self.block[block]
        what = b.now.get(n) if n < b.next else b.old.get(n) if b.old else None
        self.set(self.join(block, n), what or "blank", first, last)

    def written(self, u):
        """The unit has been answered with 0x0."""
        block, n = self.split(u.page)
        b = self.block[block]
        if n == 0:
            if self.keep and b.old is None and b.next:
                b.old = {k: v for k, v in b.now.items() if k < b.next}
            elif not self.keep:
                b.old = None
            b.now, b.next, b.failed = {}, 0, False
        assert n == b.next and not b.failed, f"block {block:x}: page {n} was accepted, {b.next} is next, failed {b.failed}"
        b.now[n] = u.data
        b.next = n + 1
        if b.next == self.pages:
            b.old = None
        self.set(u.page, u.data, u.t0, u.known())
        if n == 0:
            for k in range(1, self.pages):
                self.show(block, k, u.full, u.end)

    def refused(self, u, why):
        """An answer other than 0x0: the page shows what it showed before, but not while the write was under way."""
        if why not in (W_TIME, W_PROG, W_SPARE, W_SEVERE):      # nothing of it has ever counted
            return
        block, n = self.split(u.page)
        b = self.block[block]
        h = self.was[u.page]
        before = h[-1]
        if why == W_PROG:
            b.failed = True
            if n and n == b.next and not b.old:                 # the page itself is half written now
                self.set(u.page, "noise", u.full, u.end, u.data)
                return
        before.until(u.known())
        w = Was(before.what, max(u.came.values(), default=u.t0), before.data)
        h.append(w)

    def lost(self, first, last, what="blank"):
        """Everything is gone."""
        for page in list(self.was):
            self.set(page, what, first, last)
        self.block.clear()

    def torn(self, u):
        """A write that a reset or the loss of the link has cut short: old or new data (7.3), or an error, until the
        host has written it once more."""
        block, n = self.split(u.page)
        for k in range(self.pages) if n == 0 else (n,):         # page 0 may have taken the whole block with it
            h = self.was[self.join(block, k)]
            h.append(Was("noise", u.t0, u.data if k == n else [None] * 64))     # what it was before stays possible, too

    def there(self, u, first, last):
        """The host has learnt (0x2) that a torn write had come through after all."""
        block, n = self.split(u.page)
        b = self.block[block]
        b.now[n], b.next = u.data, n + 1
        self.set(u.page, u.data, first, last)

    def gone(self, block, last):
        """No physical block is left for it."""
        for n in range(self.pages):
            self.set(self.join(block, n), "gone", 0, last)

    def erased(self, block, first, last):
        for n in range(self.pages):
            self.set(self.join(block, n), "blank", first, last)
        self.block[block] = Block()

    # ------------------------------------------------------------ checks
    def beat(self, p, page, k, t0, t1, info, status, data, soft=()):
        """None if this beat of a page may look like that at port p, or a text."""
        for u in self.open.get(page, ()):
            if u.t0 > t1 or u.end is not None and u.end < t0:
                continue
            came = u.came.get(k, FAR)
            if status in (OK, *soft) and data == u.data[k] and came < t1:
                return None
            if status == PENDW and data == ZERO and u.held(p, t0, t1):
                return None
            if status == PENDW and data == ZERO and came > t0 - SETTLE:
                self.settled = max(self.settled, t0 - came)
                return None
        for w in reversed(self.was[page]):
            if w.first > t1 or w.last[p] < t0:
                continue
            if w.what == "blank":
                if status == ERASED and data == ZERO:
                    return None
            elif w.what == "gone":
                if status == ADDR and data == ZERO:
                    return None
            elif w.what == "noise":
                if status in (UECC, ERASED) and data == ZERO or status in (OK, CECC) and data == w.data[k]:
                    return None
            elif status in (OK, *soft) and data == w.what[k]:
                return None
        return (f"page {page:x} beat {k}, read at port {p} at {t0}, answered at {t1}: status {status:x}/{info}, data {data[:16]}..{data[-8:]}; "
                f"history {self.was[page][-4:]}, writes {[(u.t0, u.end, u.came.get(k), sorted(u.status)) for u in self.open.get(page, ())][-3:]}")


class Log:
    """Reads the log of the bench step by step and ties it to the commands that were sent."""
    def __init__(self, path):
        self.path, self.at = path, 0
        self.rd = [deque() for _ in range(4)]                   # sent, not accepted yet, in order
        self.wr = [deque() for _ in range(4)]
        self.dat = [deque() for _ in range(4)]                  # accepted or not, data not complete
        self.r_open = defaultdict(deque)                        # (port, id) -> commands that wait for answers
        self.b_open = defaultdict(deque)
        self.reads, self.writes, self.cuts = [], [], []

    def sent(self, reads=(), writes=()):
        for c in reads:
            self.rd[c.p].append(c)
        for c in writes:
            self.wr[c.p].append(c)
            self.dat[c.p].append(c)

    def step(self):
        with open(self.path) as f:
            f.seek(self.at)
            text = f.read()
        text = text[:text.rfind("\n") + 1]
        self.at += len(text)
        for line in text.splitlines():
            k, *a = line.split()
            t = int(a[0])
            if k == "R":
                p, id, last, resp, user = map(int, a[1:6])
                q = self.r_open[p, id]
                assert q, f"answer that nobody has asked for: {line[:60]}"
                c = q[0]
                c.beats.append((t, last, resp, user >> 6, user >> 2 & 15, a[6]))
                assert user & 3 == c.user & 3, f"packet type of the answer: {line[:60]}"
                assert last == (len(c.beats) == c.len + 1), f"RLAST at beat {len(c.beats)} of {c.len + 1}: {line[:60]}"
                if last:
                    q.popleft()
            elif k == "A":
                c = self.rd[int(a[1])].popleft()
                assert (c.id, c.addr, c.len, c.user) == (int(a[2]), int(a[3], 16), int(a[4]), int(a[5])), line
                c.t = t
                self.r_open[c.p, c.id].append(c)
                self.reads.append(c)
            elif k == "W":
                c = self.wr[int(a[1])].popleft()
                assert (c.id, c.addr, c.len, c.user) == (int(a[2]), int(a[3], 16), int(a[4]), int(a[5])), line
                c.t = t
                self.b_open[c.p, c.id].append(c)
                self.writes.append(c)
            elif k == "D":
                p = int(a[1])
                c = self.dat[p][0]
                c.d.append(t)
                assert int(a[2]) == (len(c.d) == c.len + 1), line
                if int(a[2]):
                    self.dat[p].popleft()
            elif k == "B":
                p, id, resp, user = map(int, a[1:5])
                q = self.b_open[p, id]
                assert q, f"answer that nobody has asked for: {line}"
                c = q.popleft()
                assert len(c.d) == c.len + 1, f"answer before the last beat: {line}"
                assert user & 3 == c.user & 3, f"packet type of the answer: {line}"
                c.end, c.resp, c.info, c.status = t, resp, user >> 6, user >> 2 & 15
                assert resp == (0 if c.status == 0 else 2), f"BRESP does not fit to the status: {line}"
            elif k == "X":
                what = int(a[1])
                self.cuts.append((t, what))
                if what in (0, 2):                              # the host forgets what it was doing
                    for q in (*self.rd, *self.wr, *self.dat):
                        q.clear()
                    self.r_open.clear()
                    self.b_open.clear()
            else:
                raise AssertionError(line)

    def quiet(self):
        return not any(self.r_open.values()) and not any(self.b_open.values()) and not any(self.rd) and not any(self.wr)
