"""What hbf_csr has to answer, written from sections 5.2.4.1 to 5.2.4.9 and 5.9.2 of the specification; where that leaves
the answer open, from notes_hbf_csr.md. No part of it comes from the design.

An answer is (status, info, data); data None: not compared. `Csr.command` gives one answer per beat of a read and one
for a write. A set of possible answers stands where the time decides (a job that may or may not be over)."""
import spec_regs

K64 = 0x9E3779B97F4A7C15
M64 = (1 << 64) - 1
ADM = 0x3FFF
# additional information that goes with a status that is not 0
UNFIT, UNREADY, MUTE, FAILED, LENGTH, BUSY, RESERVED = 1, 2, 3, 4, 5, 6, 7


def h64(x):
    """As in tb_hbf_csr.sv: contents of the tables of the block management."""
    y = (x + 1) * K64 & M64
    return y ^ y >> 31


def flash_status(addr):
    """What the stand-in for the cores answers to a command, as in tb_hbf_csr.sv."""
    return {1: 4, 2: 5, 3: 8}.get(h64(addr >> 12) & 15, 0)


class Csr:
    def __init__(self, pl, lb, bk, zb=1):
        self.pl, self.lb, self.bk, self.zb = pl, lb, bk, zb
        self.words = spec_regs.words(pl, lb, bk, zb)
        self.blocks = 1 << pl + lb
        self.zones = 1 << lb - zb
        self.hw = {}                    # offset: value of a register that comes from the hardware; None: do not compare
        self.aon = {}                   # offset: always-on registers
        self.reset()
        self.run = True
        self.erasing = False            # a Secure Erase is under way
        self.link = [0] * 8             # counters of the link
        self.log = {}                   # (page, beat): (status, data), for tests that know the log
        self.log_empty = set()

    def reset(self):
        self.val = {o: w.reset or 0 for o, w in self.words.items()}
        self.acts = []                  # (offset, value) of writes that make something happen

    # ---------------------------------------------------------------- tables of the block management
    def entry(self, b):
        m, p = h64(0x20000 + b) & (1 << 31) - 1, h64(0x40000 + b) & (1 << 40) - 1
        f = dict(blank=m >> 30 & 1, failed=m >> 29 & 1, retired=m >> 28 & 1, over=m >> 27 & 1, busy=m >> 26 & 1, keep=m >> 25 & 1,
                 next=m >> 14 & 0x7FF, lost=p >> 36 & 3, pec=p >> 20 & 0xFFFF, reads=p & 0xFFFFF)
        return f

    def info(self, off):
        """Two words per block from 0x10000 on."""
        e = self.entry(off >> 3)
        if off & 4:
            return e["next"] << 16 | e["pec"]
        return (e["retired"] << 31 | e["failed"] << 30 | e["blank"] << 29 | e["over"] << 28 | e["keep"] << 27 | e["busy"] << 26
                | e["lost"] << 24 | e["reads"])

    def cycles(self, zone):
        n = self.blocks // self.zones
        return sum(e["pec"] for e in map(self.entry, range(zone * n, zone * n + n)) if not e["retired"]) & 0xFFFFFFFF

    def bitmap(self, unit):
        return sum(h64(0x1000 + 8 * unit + l) << 64 * l for l in range(8))

    # ---------------------------------------------------------------- registers
    def read(self, off):
        """Value of a word below 0x400, None if it cannot be known here."""
        return self.hw[off] if off in self.hw else self.val.get(off, 0)

    def write(self, off, value):
        w = self.words.get(off)
        if w is None or not w.there:
            return
        self.val[off] = w.write(self.val[off], value)
        if w.acts:
            self.acts.append((off, value))

    def register(self, wr, mmio, off, value):
        """One access to a register: status, info, data."""
        if off & 3:
            return 1, 0, 0
        if not mmio:                                            # table 15, lives in the always-on part
            if off >= 0x400:
                return 1, 0, 0
            if wr:
                self.aon[off] = value
                return 0, 0, 0
            return 0, 0, self.aon.get(off, 0)
        if off < 0x400:
            if off not in self.words:                           # nothing of table 16 and none of ours
                return 1, 0, 0
            if wr:
                self.write(off, value)
                return 0, 0, 0
            return 0, 0, self.read(off)
        zone = off < 0x400 + 4 * self.zones
        block = 0x10000 <= off < 0x10000 + 8 * self.blocks
        if not zone and not block:
            return 1, 0, 0
        if wr:
            return 0, 0, 0
        if not self.run:
            return 4, UNREADY, 0
        return 0, 0, self.cycles((off - 0x400) // 4) if zone else self.info(off - 0x10000)

    # ---------------------------------------------------------------- commands
    def command(self, wr, addr, user, ln, data=0):
        """All answers to one command. data: 512 bits of the first beat; beat i of a burst has i * 0x11111111 more in the
        lowest word (as tb_hbf_csr.sv makes it)."""
        op, hi, n = addr & 0xFF, addr >> 8, ln + 1
        reserved = user >> 2
        ends = lambda st, inf=0, d=0: [(st, inf, d)] * (1 if wr else n)
        if user & 3 != 2:
            return ends(3)                                      # no scratchpad; type 11 is reserved
        if wr and op == 0x01 or not wr and op == 0x02:          # Set Feature, Get Feature
            if reserved:
                return ends(1, RESERVED)
            if ln:
                return ends(4, LENGTH)
            w = self.words.get(hi)
            if w is None or not w.there:
                return ends(1)
            if not wr:
                return ends(0, 0, self.read(hi))
            if not w.mask and not w.acts:                       # first the place, then whether it can be written, then the value
                return ends(3)
            if data >> 32 or not self.fits(hi, data):
                return ends(2)
            self.write(hi, data)
            return ends(0)
        if wr and op == 0x03:                                   # Secure Erase
            ct, ses = hi & 3, hi >> 2 & 3
            if reserved or hi >> 4:
                return ends(1, RESERVED)
            if ln:
                return ends(4, LENGTH)
            if ses >= 2 or ct == 3:
                return ends(1)
            if ses == 0:
                return ends(0)
            if ct == 2:
                if data == 0 or data >> self.zones:
                    return ends(2)
            elif data:
                return ends(2)
            return ends(3) if self.erasing else ends(0) if self.run else ends(4, UNREADY)
        if not wr and op == 0x04:                               # Get Log Page
            page, off = hi & 15, hi >> 8 & 0xFFFF
            if page > 3:
                return ends(1)
            if reserved or hi >> 4 & 15 or hi >> 24:
                return ends(2, RESERVED)
            if off + n > (2, 16, 8, 16)[page]:
                return ends(2)
            if page in self.log_empty:
                return ends(3)
            return [(0, 0, self.log.get((page, off + i))) for i in range(n)]
        if wr and op == 0x07:                                   # BIST
            return ends(1)
        if wr and op == 0x08:                                   # Zone Remapping
            if reserved or hi >> 8:
                return ends(2, RESERVED)
            if ln:
                return ends(4, LENGTH)
            if hi:
                return ends(2)
            if self.val[0x00C] >> 6 & 3 != 2:                   # BUCC.WLS
                return ends(5)
            pairs = [(data >> 32 * i & 0xFFFF, data >> 32 * i + 16 & 0xFFFF) for i in range(16)]
            pairs = [p for p in pairs if p[0] != p[1]]
            ids = [z for p in pairs for z in p]
            if len(set(ids)) < len(ids) or any(z >= self.zones for z in ids):
                return ends(1)
            if not pairs:
                return ends(0)
            return ends(0) if self.run else ends(4, UNREADY)
        if not wr and op == 0x09:                               # Read UCIe Errors
            if reserved or hi:
                return ends(2, RESERVED)
            if ln:
                return ends(2)
            return ends(0, 0, sum(w << 32 * i for i, w in enumerate(self.link)))
        if not wr and op == 0x0A:                               # Reduced Capacity
            kind, off = hi & 0xFF, hi >> 8 & 0xFFFF
            if kind > 2:
                return ends(1)
            if reserved or hi >> 24:
                return ends(2, RESERVED)
            if off + n > max(1, self.blocks // 512):
                return ends(2)
            if kind:
                return [(0, 0, self.log.get((kind + 4, off + i))) for i in range(n)]
            return ends(4, UNREADY) if not self.run else [(0, 0, self.bitmap(off + i)) for i in range(n)]
        if op == 0x20:                                          # Register Read, Register Write
            if reserved >> 1 or hi >> 24:
                return ends(1, RESERVED)
            out = [self.register(wr, reserved & 1, hi + 4 * i, (data & 0xFFFFFFFF) + 0x11111111 * i & 0xFFFFFFFF) for i in range(n)]
            return [next((a for a in out if a[0]), (0, 0, 0))] if wr else out
        return ends(3)                                          # nothing of table 9 on this channel

    def fits(self, off, data):
        """Set Feature: may this value be written to the register?"""
        w = self.words[off]
        if off == 0x014:                                        # BUCR
            return data >> 8 == 0x484246 and data & 0xFF < 3
        if off == 0x018:                                        # TMON: two bits are printed as RW
            return data < 4
        if off == 0x140:                                        # LOCKOUT
            return data < 2
        if off == 0x370:                                        # ISTAT
            return data < 1 << 15
        if off == 0x37C:                                        # CTRL
            return data < 16
        return w.clean(data)


class Log:
    """Counters, logs and causes as notes_hbf_csr.md describes them, made from the events that went in."""
    KIND = dict(READ=1, PROG=2, ERASE=3, REFRESH=4, LINK=8)

    def __init__(self, pl, lb, bk):
        self.pl, self.lb, self.bk = pl, lb, bk
        self.max_lvl, self.thr, self.kinds = 3, 5, 0x6EE
        self.cold()

    def cold(self):
        self.n = dict.fromkeys("read corr many retry lost erased pfail efail start train link drop units pages erases".split(), 0)
        self.map = set()                # blocks to be written anew
        self.err = {s: [] for s in range(7)}    # entries of the error log that must come, by source, in their order
        self.lnk = []

    def block(self, page):
        return page >> self.pl + self.bk << self.pl | page & (1 << self.pl) - 1

    def page(self, cyc, ch, v):
        """A page that was read: {uecc, erased, ncorr[3], lvl[3], page[23]}. Returns the causes."""
        uecc, erased, ncorr, lvl, page = v >> 30 & 1, v >> 29 & 1, v >> 26 & 7, v >> 23 & 7, v & 0x7FFFFF
        lost = uecc and lvl >= self.max_lvl
        many = not uecc and not erased and self.thr != 7 and ncorr >= self.thr
        n = self.n
        n["read"] += 1
        n["corr"] += not uecc and not erased and ncorr > 0
        n["many"] += many
        n["retry"] += lvl > 0
        n["lost"] += lost
        n["erased"] += erased
        if lost or many:
            self.map.add(self.block(page))
            if self.kinds >> (1 if lost else 0) & 1:
                self.err[4 + ch].append((cyc, (1, 4 if lost else 5, 0, lvl, 0, page)))
        return (1 << 1 if lost else 0) | (1 << 4 if lost or many else 0)

    def event(self, cyc, src, v):
        kind, code, info, lvl, phys, page = v >> 40, v >> 36 & 15, v >> 33 & 7, v >> 30 & 7, v >> 23 & 127, v & 0x7FFFFF
        self.n["pfail"] += kind == 2
        self.n["efail"] += kind == 3
        if kind == 4:
            self.map.add(self.block(page))
        if self.kinds >> kind & 1:
            self.err[src].append((cyc, (kind, code, info, lvl, phys, page)))
        return 1 << kind if kind != 1 else 0

    def link(self, cyc, code):
        self.n["train"] += code == 2
        self.n["link"] += code == 3 or 5 <= code <= 9
        self.lnk.append((cyc, code))
        if self.kinds >> 8 & 1:
            self.err[6].append((cyc, (8, code, 0, 0, 0, 0)))
        return 1 << 8


def entry(w):
    """Four words of a log: (number, time, fields) or None."""
    if not w[2] >> 31:
        assert w == [0, 0, 0, 0], f"an empty place is not 0: {w}"
        return None
    assert w[3] >> 30 == 0 and not w[2] >> 16 & 1
    return w[0], w[1] | (w[2] & 0xFFFF) << 32, (w[2] >> 27 & 15, w[2] >> 23 & 15, w[2] >> 20 & 7, w[2] >> 17 & 7, w[3] >> 23, w[3] & 0x7FFFFF)
