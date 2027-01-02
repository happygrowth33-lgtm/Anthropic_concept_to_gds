"""What the copy commands mean: two memories and what every command does to them. Written from the text of the commands (docs/design/dma.md), not from the circuit.

Flash: pages of 4 KiB = 64 beats of 64 bytes, channel page = {page, lane}. HBM: words of 256 bytes. What nobody wrote is fill(), as in dma_tb_pkg.sv.
A test is a folder of text files for tb_dma.sv; judge() reads what the bench has seen and compares.
"""
import numpy as np

RING = 0                                                # set by the test: words of HBM that belong to the stream of weights
U32 = np.uint32


def fill(space, n):
    """64 bytes for every number in n -> (len(n), 16) words of 32 bits, lowest first."""
    n = np.asarray(n, dtype=U32).reshape(-1, 1)
    with np.errstate(over="ignore"):
        x = n * U32(0x9E3779B1) + U32(space * 0x7F4A7C15 & 0xFFFFFFFF)
        x ^= x >> U32(15)
        x = x * U32(0x85EBCA77)
        x ^= x >> U32(13)
        y = (x + np.arange(16, dtype=U32) * U32(0x2545F491)) * U32(0xC2B2AE35)
        return y ^ (y >> U32(16))


def page_of(pg):
    return fill(0, np.arange(64, dtype=np.int64) + pg * 64)


def word_of(w):
    return fill(1, np.arange(4, dtype=np.int64) + w * 4)


def to_hex(a):
    """Lowest word of 32 bits at the right end, as Verilog prints it."""
    return a.reshape(-1)[::-1].astype(">u4").tobytes().hex()


def from_hex(s):
    return np.frombuffer(bytes.fromhex(s), ">u4")[::-1].astype(U32)


class Memories:
    """The two memories. page(), word(): contents; None: blank (erased and not written since)."""

    def __init__(self, pl_lg, blk_lg, cap=1 << 24, keep=True, lost=(), pfail=None, hbm=None, blank=False):
        self.pl, self.bl, self.cap, self.keep = pl_lg, blk_lg, cap, keep
        self.pages, self.words = {}, dict(hbm or {})        # what is different from the start
        self.lost, self.pfail, self.soft = set(lost), dict(pfail or {}), {}     # soft: how often a page is given up although it is good
        self.next, self.failed, self.before = {}, set(), {}   # of a block: page that may follow; pages from before the rewrite
        self.blank, self.filled = blank, set()              # blank: at the start nothing is written (the real base die). filled: blocks that have been written once since then, up to any page:
        # nothing was kept for them, so the next page 0 keeps what stands there now (states `filled` and `rewrite`, head of rtl/hbf/hbf_blk.sv)
        self.loose_words, self.loose_pages = set(), set()       # (word, quarter), page: may hold anything, or one of two things, after a fault or a reset

    def block(self, pg):
        return pg >> self.pl + self.bl, pg & (1 << self.pl) - 1

    def index(self, pg):
        return pg >> self.pl & (1 << self.bl) - 1

    def pages_of(self, b):
        return [(b[0] << self.bl | i) << self.pl | b[1] for i in range(1 << self.bl)]

    def page(self, pg):
        return self.pages[pg] if pg in self.pages else page_of(pg)

    def word(self, w):
        return self.words[w] if w in self.words else word_of(w)

    # ------------------------------------------------------------ a page of a command. Return: code of the answer
    def to_hbm(self, pg, words):
        """words: for every beat (word, quarter) in HBM."""
        code = 1 if pg >= self.cap else 7 if self.page(pg) is None else 4 if pg in self.lost or self.soft.get(pg) else 0      # a page that was erased is never sensed
        if code == 4 and self.soft.get(pg):
            self.soft[pg] -= 1
        if code:
            self.loose_words |= set(words)
            return code
        d = self.page(pg)
        for bt, (w, q) in enumerate(words):
            v = self.word(w).copy()
            v[q] = d[bt]
            self.words[w] = v
            (self.loose_words.add if pg in self.loose_pages else self.loose_words.discard)((w, q))
        return 0

    def to_flash(self, pg, words):
        b, i = self.block(pg), self.index(pg)
        if pg >= self.cap:
            return 1
        full = 1 << self.bl
        at = self.next.get(b, full)
        if i:
            if at < 0:
                raise ValueError(f"page {pg}: the test must not go on with a block that a reset has cut off")
            if b in self.failed:
                return 6
            if i < at:
                return 2
            if i > at:
                return 6
        data = np.stack([self.word(w)[q] for w, q in words])
        if self.pfail.get(pg, 0) > 0:
            self.pfail[pg] -= 1
            self.failed.add(b)
            if i == 0 and not self.keep:                        # the erase before it was good, so the old pages are gone
                self.pages |= dict.fromkeys(self.pages_of(b))
            return 7
        if i == 0:
            old = self.pages_of(b)
            if self.blank and b not in self.next:
                self.filled.add(b)
                self.pages |= dict.fromkeys(old)
            elif b in self.filled:
                self.filled.discard(b)
                self.before[b] = {p: self.page(p) for p in old}
            elif at == full and b not in self.failed or at < 0:
                self.before[b] = {p: self.page(p) for p in old}     # a rewrite that starts again shows what was there before the first one
            for p in old:
                self.pages[p] = self.before.get(b, {}).get(p, self.page(p)) if self.keep else None
            self.failed.discard(b)
        self.pages[pg] = data
        (self.loose_pages.add if self.loose_words & set(words) else self.loose_pages.discard)(pg)
        self.lost.discard(pg)
        self.next[b] = i + 1
        return 0


def as_page(word):
    """Where the beats of a page stand in HBM: 16 words, four beats in each, lowest first."""
    return [(word + bt // 4, bt % 4) for bt in range(64)]


def as_weights(word, lane):
    """One page out of a group of four, as the readers deliver weights: 64 words, each with a beat of lanes 3, 2, 1, 0."""
    return [(word + bt, lane) for bt in range(64)]


class Command:
    """items: None for a run of pages, else a list of (channel page, word, more, groups): 1 + more pages or groups of four pages behind each other. The words at
    `word` hold them, count limits them."""

    def __init__(self, write, page, word, count, tag=0, win=0, items=None, at=0, after=-1):
        self.write, self.page, self.word, self.count, self.tag, self.win, self.items, self.at, self.after = write, page, word, count, tag, win, items, at, after

    def parts(self):
        """[(channel page, first word, more, groups)]: what is checked as one."""
        if self.items is None:
            return [(self.page, self.word, self.count - 1, 0)] if self.count else []
        return self.items[:self.count]

    def pages_of(self, part):
        """[(channel page, places of its beats)] in order."""
        pg, word, more, groups = part
        if groups:
            return [(pg + 4 * g + lane, as_weights(word + 64 * g, lane)) for g in range(more + 1) for lane in range(4)]
        return [(pg + j, as_page(word + 16 * j)) for j in range(more + 1)]

    def refused(self, part, lo, hi):
        pg, word, more, groups = part
        return word < lo or word + (64 if groups else 16) * (more + 1) > hi or bool(groups and (self.write or pg & 3))

    def pages(self, lo=0, hi=1 << 25):
        """All pages that this command moves."""
        return [x for part in self.parts() if not self.refused(part, lo, hi) for x in self.pages_of(part)]

    def line(self):
        return f"{self.at} {self.after} {self.tag} {self.win} {int(self.items is not None)} {self.write} {self.page} {self.word} {self.count}"


def list_words(word, items, count):
    """-> {word: contents} of the list in HBM, with its end mark if there is room for one behind the last item."""
    n = [w << 32 | groups << 31 | more << 24 | (pg & 3) << 22 | pg >> 2 for pg, w, more, groups in items]
    if len(items) < max(count, 1) or len(items) % 32:
        n.append(0xFFFFFFFFFFFFFFFF)
    n += [0x5A5A5A5A5A5A5A5A] * (-len(n) % 32)                  # nobody may look at what stands behind the end
    a = np.array(n, np.uint64).view(U32).reshape(-1, 4, 16)
    return {word + i: a[i].copy() for i in range(len(a))}


def write_test(work, cmds, parts=(), windows=(), lost=(), pfail=None, hbm=None, soft=None):
    (work / "cmds.txt").write_text("".join(c.line() + "\n" for c in cmds))
    (work / "parts.txt").write_text("".join(f"{k} {p} {n}\n" for k, p, n in parts))
    (work / "win.txt").write_text("".join(f"{a} {b} {c}\n" for a, b, c in windows))
    (work / "lost.txt").write_text("".join(f"{p}\n" for p in sorted(lost)))
    (work / "pfail.txt").write_text("".join(f"{p} {n}\n" for p, n in sorted((pfail or {}).items())))
    (work / "soft.txt").write_text("".join(f"{p} {n}\n" for p, n in sorted((soft or {}).items())))
    (work / "hbm.txt").write_text("".join(f"{w} {to_hex(v)}\n" for w, v in sorted((hbm or {}).items())))


def each_write(work, seen, answered, order_w, cut):
    """Every single write of a copy to HBM: as often as the commands say, and each while a command that has ordered it is open."""
    given = {int(s[1]): int(s[2]) for s in seen if s[0] == "S"}
    times, late, n_late = {}, [], 0
    for ln in (work / "hbm.log").read_text().splitlines():
        w, t = map(int, ln.split())
        times.setdefault(w, []).append(t)
        if not any(given.get(n, 1 << 60) <= t < answered.get(n, (0, 1 << 60))[1] for n in order_w.get(w, ())):
            n_late += 1
            if len(late) < 3:
                late.append(f"HBM word {w} is written at {t}, but no command for it is open; its commands: {[(n, given.get(n), answered.get(n, (0, 0))[1]) for n in order_w.get(w, ())][:4]}")
    if n_late:
        late.append(f"{n_late} writes to HBM outside of the time of their command")
    often = [w for w, n in order_w.items() if len(times.get(w, ())) != len(n) and not set(n) & cut]
    if often:
        w = often[0]
        late.append(f"{len(often)} words of HBM are not written as often as they are ordered, word {w}: {len(times.get(w, ()))} instead of {len(order_w[w])} times")
    return late


def judge(work, mem, cmds, windows=(), ring=0, late=0, lo=0, hi=1 << 25, some=False, notes=None):
    """-> list of what is wrong. mem: contents at the start; it is changed into what must be there at the end. late: cycles that a program may
    end behind the end of its window (0). lo, hi: words of HBM that copies and lists may touch. some: pages that are lost by the dozen need not be told one by
    one, as long as the command says that something is missing. notes: a dictionary that gets the shortest time from the last word of a copy to its answer.
    A command with tag 256 is a reset: commands that were given before it and not answered have no meaning, their places may hold the old or the new."""
    bad = []
    seen = [ln.split() for ln in (work / "seen.out").read_text().splitlines()]
    model = (work / "flash.out").exists()                       # else the real channel of the base die stands there: its contents show when they are read
    flash = [[ln.split()[0], *map(int, ln.split()[1:])] for ln in (work / "flash.out").read_text().splitlines()] if model else []
    wrong, answer = {}, {}
    allowed_w, allowed_b, wins, torn = set(), set(), {}, set()
    last_w, last_p = {}, {}                                     # word, page: the command that has written it last
    order_w = {}                                                # word: the commands that write it, one entry for every time
    resets = [n for n, c in enumerate(cmds) if c.tag == 256]
    has_answer = {int(s[1]) for s in seen if s[0] == "D"}
    cut = {n for n, c in enumerate(cmds) if n not in has_answer and any(z > n for z in resets)}
    for n, c in enumerate(cmds):
        if c.tag == 256:
            continue
        errs = []
        if n in cut:
            for pg, words in c.pages(lo, hi):
                torn.add(pg)
                if not c.write:
                    for w in {w for w, _ in words}:
                        order_w.setdefault(w, []).append(n)
                if c.write:
                    b = mem.block(pg)
                    allowed_b.add(b)
                    mem.loose_pages |= set(mem.pages_of(b))
                    mem.next[b] = -1                            # only a page 0 is good for this block now
                    wins.setdefault(pg, set()).add(c.win)
                else:
                    allowed_w |= {w for w, _ in words}
                    mem.loose_words |= set(words)
            continue
        if c.items is None and any(c.refused(p, lo, hi) for p in c.parts()) or c.items is not None and c.count and not lo <= c.word < hi:
            wrong[n], answer[n] = [], 2
            continue
        for part in c.parts():
            if c.refused(part, lo, hi):
                errs.append((part[0], 15))
                continue
            if not c.write:
                for w in {w for _, words in c.pages_of(part) for w, _ in words}:
                    order_w.setdefault(w, []).append(n)
            for pg, words in c.pages_of(part):
                if c.write:
                    allowed_b.add(mem.block(pg))
                    wins.setdefault(pg, set()).add(c.win)
                    last_p[pg] = n
                    code = mem.to_flash(pg, words)
                else:
                    allowed_w |= {w for w, _ in words}
                    last_w |= dict.fromkeys((w for w, _ in words), n)
                    code = mem.to_hbm(pg, words)
                if code:
                    errs.append((pg, code))
        wrong[n], answer[n] = errs, int(bool(errs))
    # answers: every command once, its errors before
    answered, errors = {}, []
    for k, *v in seen:
        v = [int(x) for x in v]
        if k == "E":
            errors.append(v)
        elif k == "D":
            n, err, t = v
            if n in answered or n < 0:
                bad.append(f"command {n} is answered twice or was never given, cycle {t}")
                continue
            answered[n] = (err, t)
        elif k == "X":
            bad.append(f"stuck at cycle {v[0]}")
    for n, c in enumerate(cmds):
        if c.tag == 256 or n in cut:
            continue
        if n not in answered:
            bad.append(f"command {n} ({c.line()}) has no answer")
            continue
        err, t = answered[n]
        if err != answer[n]:
            bad.append(f"command {n} ({c.line()}): dn_err {err} instead of {answer[n]}, {len(wrong[n])} pages have an error {wrong[n][:3]}")
        for pg, code in wrong[n]:
            hit = [e for e in errors if e[0] == pg and e[1] == code and e[2] <= t]
            if hit:
                errors.remove(hit[0])
            elif not some or code != 4 or err != 1:
                near = [e for e in errors if e[0] == pg]
                bad.append(f"command {n}: page {pg} must be reported with code {code} before cycle {t}; seen for this page: {near}")
    bad += [f"page {e[0]} is reported with code {e[1]} at cycle {e[2]} without a reason" for e in errors if e[0] not in torn]
    # HBM
    got, early, near = {}, [], 1 << 60                          # early: the answer has come before the work was done; near: the shortest time between the two
    for ln in (work / "hbm.out").read_text().splitlines():
        w, n, t, d = ln.split()
        got[int(w)] = (int(n), from_hex(d).reshape(4, 16))
        after = answered.get(last_w.get(int(w)), (0, 1 << 60))[1] - int(t) if int(n) else 1 << 60
        near = min(near, after)
        if after <= 0:
            early.append(f"HBM word {w} is written at {t}, after the answer of command {last_w[int(w)]}")
    if (work / "hbm.log").exists():
        bad += each_write(work, seen, answered, order_w, cut)
    if notes is not None:
        notes["cycles_from_word_to_answer"] = near if near < 1 << 50 else None
    n_bad = 0
    for w, (n, d) in got.items():
        if w < ring:
            continue
        if n and w not in allowed_w:
            bad.append(f"HBM word {w} has been written {n} times, but no command says so")
        off = [q for q in range(4) if (w, q) not in mem.loose_words and not np.array_equal(d[q], mem.word(w)[q])]
        if off:
            n_bad += 1
            if n_bad < 4:
                bad.append(f"HBM word {w} is wrong in quarters {off}")
    for w in mem.words:
        if w not in got and not any((w, q) in mem.loose_words for q in range(4)):
            n_bad += 1
            if n_bad < 4:
                bad.append(f"HBM word {w} must have been written")
    if n_bad >= 4:
        bad.append(f"{n_bad} words of HBM are wrong")
    # flash
    n_bad, there = 0, set()
    for ln in (work / "flash_mem.out").read_text().splitlines() if model else []:
        pg, full, *d = ln.split()
        pg = int(pg)
        there.add(mem.block(pg))
        if pg in mem.loose_pages:
            continue
        want = mem.page(pg)
        if (int(full) == 0) != (want is None) or want is not None and not np.array_equal(np.stack([from_hex(x) for x in d]), want):
            n_bad += 1
            if n_bad < 4:
                bad.append(f"flash page {pg} (block {mem.block(pg)}, page {mem.index(pg)} in it) is wrong, blank: {full == '0'}")
    if n_bad >= 4:
        bad.append(f"{n_bad} pages of the flash are wrong")
    if there - allowed_b:
        bad.append(f"blocks {sorted(there - allowed_b)[:4]} have been written, but no command says so")
    for b in {mem.block(p) for p in mem.pages if p not in mem.loose_pages} - there if model else []:
        bad.append(f"block {b} has not been written")
    # programs: in order, one after another on a plane, inside a window if the command says so
    last, at, ended = {}, {}, {}
    for r in flash:
        if r[0] == "C":                                         # cut off by a reset
            at[mem.block(r[1])] = -2
        if r[0] != "P":
            continue
        _, pg, t0, t1, er, code = r
        b, i = mem.block(pg), mem.index(pg)
        if t0 < last.get(b[1], 0):
            bad.append(f"page {pg}: the program starts at {t0}, but its plane is busy until {last[b[1]]}")
        last[b[1]] = t1
        if i and at.get(b, -1) != i - 1:
            bad.append(f"page {pg} is programmed after page {at.get(b)} of its block")
        at[b] = i if not code else -2
        if pg in last_p:
            ended[pg] = t1
        if wins.get(pg) == {1} and not any(a <= t0 and t1 <= z + late for a, z, _ in windows):
            bad.append(f"page {pg} is erased or programmed from {t0} to {t1}, outside of every window")
    early += [f"page {pg} is programmed until {t}, after the answer of command {last_p[pg]}" for pg, t in ended.items() if t >= answered.get(last_p[pg], (0, 1 << 60))[1]]
    bad += early[:3] + ([f"{len(early)} words or pages were not there yet when the answer came"] if len(early) > 3 else [])
    v = [int(x) for x in next(s for s in seen if s[0] == "V")[1:]]
    v[0] &= ~sum(bit for bit, codes in ((1 << 6, {2}), (1 << 7, {6})) if any(e[1] in codes for x in wrong.values() for e in x))      # a command that asks for it
    if v[0]:
        bad.append(f"rules of the flash broken: {v[0]:010b}")
    if v[1]:
        bad.append(f"{v[1]} wrong words for the staging")
    if v[5] and not any(s[0] == "X" for s in seen):
        bad.append(f"{v[5]} pages of weights did not come")
    return bad
