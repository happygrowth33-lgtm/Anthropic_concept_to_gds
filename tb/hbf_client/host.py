"""Reference driver of one HBF channel: what the firmware of the NPU's control processor does, step by step.

The channel is reached through its ports only: registers over the UCIe sideband, flash and ADMIN commands over AXI. All
that depends on the bench is in the `port` object; a firmware, or another bench, brings its own with

  await port.reg(offset)            a register of the channel (MMIO space, offsets below 0x1000)
  await port.reg(offset, value)     the same, written
  await port.write(addr, mem, n, **how)   n bursts from beat `mem` of the NPU's memory; [(status, info)] per burst
  await port.read(addr, mem, n, **how)    n bursts into the memory; [(status, info)] per burst, the worst of its beats
        how: step = 4096 bytes, mstep = 64 beats from one burst to the next, len = 63, user = 0, most = bursts under way
  await port.beats(mem, n)          n beats of 64 bytes of the memory, as int
  await port.poke(mem, beats)       the other way round
  await port.wait(us)               let time pass;  port.irq() -> level of the interrupt

Page numbers: page = {block of the plane, row, plane}, a "row of blocks" is block number b of all planes. A block is
written row by row, without gaps, from row 0 to the last one: that is the only order the NAND allows.
The driver does one thing at a time; the weight reader goes on beside it.
Offsets, bits and codes: rtl/hbf/gen_csr.py --table and tables 12, 13, 16 of the specification.
"""

# registers (byte offsets)
BUCCAP, BUCC, BUCSTS, BUCR, TMON, FIOSZ, TMR0, REDCAP = 0x00, 0x0C, 0x10, 0x14, 0x18, 0x3C, 0x100, 0x14C
VID, GEO, MAXDLU, ZONES, ZONESZ, ADMID = 0x300, 0x304, 0x318, 0x31C, 0x320, 0x324
RDCFG, BLKCFG, RDLIM, WRCFG, STAT, BLOCKS, SPARE, ISTAT, IMASK = 0x330, 0x334, 0x338, 0x33C, 0x350, 0x364, 0x368, 0x370, 0x374
CTRL, NERR, NLOST, JOBZ, TIME, JOB, COPY = 0x37C, 0x380, 0x38C, 0x394, 0x390, 0x35C, 0x358
SNAP, FORGET, CLEAR, RELEASE = 1, 2, 4, 8       # bits of CTRL

# status of a read (table 12) and of a write (table 13)
R_OK, R_ADDR, R_OFF, R_FIELD, R_LOST, R_WORN, R_AGAIN, R_BLANK, R_GONE, R_HOT, R_PENDING = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0xA
W_OK, W_ADDR, W_TWICE, W_FIELD, W_FULL, W_TIME, W_ORDER, W_FAIL, W_NOSPARE, W_HOT, W_OFF = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0xD

# causes of the interrupt (bits of ISTAT and IMASK) and kinds of the error log
C_DROPPED, C_LOST, C_PROG, C_ERASE, C_WORN, C_GONE, C_SPARE, C_HEAT, C_LINK, C_TABLE, C_JOB, C_READY, C_STOPPED, C_DEAD, C_SNAP = range(15)
E_READ, E_PROG, E_ERASE, E_WORN, E_GONE, E_SPARE, E_HEAT, E_LINK, E_TABLE, E_JOB = range(1, 11)

START = {0: "not finished", 1: "new device", 2: "contents lost", 3: "contents kept", 4: "no loss of power", 5: "tables made new"}
KEPT = (3, 4)
ADMIN, MMIO = 0b010, 0b110                      # AxUSER: ADMIN command; the same with the registers of the channel for opcode 0x20


class Trouble(Exception):
    """Something the driver cannot settle by itself."""


class Hbf:
    def __init__(self, port, scratch, backup=None):
        """`scratch`: first beat of a piece of the NPU's memory for one row of pages (planes x 64 beats) and 256 beats behind it.
        `backup(page)`: beat of the memory with a good copy of a page that the flash has lost (from the host, another stack)."""
        self.p, self.scratch, self.backup = port, scratch, backup
        self.seen = 0                           # newest entry of the error log that has been dealt with
        self.lost, self.found = set(), set()    # lost pages to be replaced; those the driver has met and replaced by itself
        self.copy = self.due = 0                # newest saved copy of the tables; copies the channel still owes
        self.story = []                         # what was done, in order

    def note(self, text):
        self.story.append(text)

    # ------------------------------------------------------------ start and stop
    async def start(self, keep=1, max_prog=128, max_erase=128, retry_host=0, poll_us=1):
        """From power-up to the first flash command. Returns how the channel came up (STAT.START)."""
        reg = self.p.reg
        # 1. wait until core dies and tables are ready; at most BUCCAP.TO x 500 ms
        await self.ready(poll_us)
        # 2. who is there, how large, how is a page number made up
        if await reg(VID) >> 16 != 0x4246:
            raise Trouble("VID: not this product")
        dies, banks, self.rows, pieces, self.planes = [await reg(GEO + 4 * i) for i in range(5)]
        if dies * banks != self.planes or pieces != 64:
            raise Trouble("GEO_R1..R5: the pages of a row do not lie on all planes in turn")
        self.pages = 4 * await reg(FIOSZ)       # 4 KiB pages of the channel, every port reaches all of them
        self.blocks = self.pages // (self.planes * self.rows)
        self.units, self.adm = await reg(MAXDLU), await reg(ADMID)
        self.zones = await reg(ZONES)
        # 3. are the contents of the last session there?
        up = await reg(STAT) >> 10 & 7
        self.due = 0 if up == 3 else 2          # after an orderly stop the new copy of the tables is there before RDY
        # 4. blocks that are out of use: nothing may be put there
        self.gone = await self.bitmap(0) if await reg(REDCAP) & 1 else set()
        # 5. settings, before the first flash command: who repeats a failed read (0: the base die), blocks stay readable
        #    while they are rewritten; all causes that need somebody raise the interrupt
        await reg(RDCFG, 5 << 8 | 3 << 4 | retry_host)
        await reg(BLKCFG, 2 << 4 | keep)
        await reg(WRCFG, max_erase << 16 | max_prog << 8 | self.units)
        await reg(ISTAT, 0x7FFF)
        await reg(IMASK, 1 << C_DROPPED | 1 << C_LOST | 1 << C_PROG | 1 << C_WORN | 1 << C_GONE | 1 << C_SPARE | 1 << C_HEAT | 1 << C_TABLE)
        self.seen = await reg(NERR)
        # 6. open the door
        await reg(BUCC, await reg(BUCC) & ~0xC1 | 1 << 6 | 1)
        self.note(f"start: {START[up]}, {self.planes} planes x {self.blocks} blocks x {self.rows} pages, {len(self.gone)} blocks out of use")
        return up

    async def ready(self, poll_us=1):
        limit_us = 500_000 * (await self.p.reg(BUCCAP) >> 24 & 0xFF)
        for _ in range(int(limit_us / poll_us)):
            sts = await self.p.reg(BUCSTS)
            if sts & 2:
                raise Trouble("BUCSTS.BUCFS: the core dies do not answer")
            if sts & 1:
                break
            await self.p.wait(poll_us)
        else:
            raise Trouble("BUCSTS.RDY does not come")
        self.copy = await self.p.reg(COPY)

    async def stop(self, poll_us=10, limit_us=1_000_000):
        """The orderly stop: what is written is finished, the tables are saved, then the power may go. No command of
        the reader may be under way or come later: it would be answered with 0x2 and asked again and again."""
        reg = self.p.reg
        await reg(BUCC, await reg(BUCC) & ~1)
        for _ in range(int(limit_us / poll_us)):
            if await reg(BUCSTS) >> 2 & 3 == 2:
                self.note("stopped")
                return
            await self.p.wait(poll_us)
        raise Trouble("BUCSTS.SHST: the stop does not end")

    async def resume(self, poll_us=10):
        """After a stop without loss of power: flash commands are taken again."""
        await self.p.reg(BUCC, await self.p.reg(BUCC) | 1)
        await self.ready(poll_us)
        self.due = 0
        self.note("goes on")

    async def settled(self, poll_us=5, limit_us=100_000):
        """Twice after most starts, and twice after a block has gone bad, the channel saves its tables beside the traffic. One
        plane is away for an erase and then for each of the programs: experts that need it wait. Wait until that is over."""
        for _ in range(int(limit_us / poll_us)):
            now = await self.p.reg(COPY)
            if now >= self.copy + self.due:
                self.copy, self.due = now, 0
                return
            await self.p.wait(poll_us)
        raise Trouble(f"the tables are not saved: copy {now}, {self.copy} at the start")

    async def limits(self, max_prog, max_erase, units=None):
        """Planes that may program or erase at a time, pages that may wait."""
        await self.p.reg(WRCFG, max_erase << 16 | max_prog << 8 | (units or self.units))

    # ------------------------------------------------------------ writing
    def page(self, block, row, plane=0):
        return (block * self.rows + row) * self.planes + plane

    async def put(self, page, mem, n, limit_us=1_000_000, **how):
        """n pages from `page` on, at most one row: a page may only come when the one before it in its block has been taken.
        Pages for which there was no room (0x4), or that met severe heat (0x9), are sent again. {page: (status, info)} of the
        others that were refused."""
        left, bad, waited = [(page + k, mem + 64 * k) for k in range(n)], {}, 0
        while left:
            later = []
            for first, m, k in runs(left):
                for j, (st, info) in enumerate(await self.p.write(first << 12, m, k, most=self.units, **how)):
                    if st in (W_FULL, W_HOT):
                        later.append((first + j, m + 64 * j))
                    elif st != W_OK:
                        bad[first + j] = (st, info)
            waited = waited + 1 if len(later) == len(left) else 0       # microseconds in which not one was taken
            if waited > limit_us:
                raise Trouble(f"page {later[0][0]:x}: no room for {limit_us} us")
            left = later
            if left:
                await self.p.wait(1)
        return bad

    async def load(self, block, where, rows=None):
        """Fill a row of blocks. where(row) -> beat of the NPU's memory at which the pages of this row begin, one per plane.
        Row by row: 64 or 128 planes work at a time. With fewer `rows` the blocks stay open, more can follow later."""
        rows, again = rows or self.rows, {}
        for row in range(rows):
            bad = await self.put(self.page(block, row), where(row), self.planes)
            for page, (st, info) in bad.items():
                if failed(page, st, info):
                    again.setdefault(page % self.planes, row)
        for plane, row in sorted(again.items()):
            self.note(f"block {block}, plane {plane}: program failed in row {row}, block started again")
            await self.again(block, plane, rows, lambda r: where(r) + 64 * plane)
        return len(again)

    async def again(self, block, plane, rows, where, tries=3):
        """One block from page 0 on, after a failed program: the channel takes another physical block for it."""
        for _ in range(tries):
            for row in range(rows):
                bad = await self.put(self.page(block, row, plane), where(row), 1)
                if any(failed(page, *st) for page, st in bad.items()):
                    break
            else:
                return
        raise Trouble(f"block {block}, plane {plane}: {tries} blocks failed one after the other")

    async def refresh(self, block, planes=None, wait_us=0, tries=3):
        """Write a row of blocks anew with its own contents, readable all the time (BLKCFG.KEEP). `planes`: only these.
        `wait_us` between two rows leaves the planes to the readers for a while."""
        want = range(self.planes) if planes is None else planes
        table = await self.table(block, 0, self.planes)
        # rows that are there; a rewrite that was cut short counts as a full block
        have = {pl: self.rows if table[pl]["keep"] else table[pl]["next"] for pl in want if not table[pl]["retired"]}
        todo = have = {pl: n for pl, n in have.items() if n}
        for _ in range(tries):
            again = set()
            for row in range(max(todo.values(), default=0)):
                again |= await self.rewrite(block, row, {pl for pl, n in todo.items() if n > row} - again)
                if wait_us:
                    await self.p.wait(wait_us)
            todo = {pl: have[pl] for pl in again}
            if not todo:
                break
            # the old contents are still there: once more, into other blocks
            self.note(f"block {block}: program failed on planes {sorted(again)}, once more")
        else:
            raise Trouble(f"block {block}: {tries} blocks failed one after the other on planes {sorted(todo)}")
        if any(n < self.rows for n in have.values()):
            await self.release(block)
        self.note(f"refresh of block {block}, {len(have)} planes")

    async def rewrite(self, block, row, planes):
        """One page of each of these planes: read it, write it to the same place. Returns the planes on which it failed."""
        todo, again = [self.page(block, row, pl) for pl in sorted(planes)], set()
        await self.get(todo)
        for first, m, n in runs([(pg, self.scratch + 64 * (pg % self.planes)) for pg in todo]):
            again |= {pg % self.planes for pg, st in (await self.put(first, m, n)).items() if failed(pg, *st)}
        self.lost -= {pg for pg in todo if pg % self.planes not in again}
        return again

    async def release(self, block, poll_us=1, limit_us=1_000_000):
        """The end of a rewrite that has no last row, because the blocks were not full. Ends every rewrite in the zone; what
        an old block held behind the rows that are new is gone, so no full block may be half way there."""
        reg = self.p.reg
        await reg(JOBZ, 1 << block * self.rows * self.planes // await reg(ZONESZ))
        await reg(CTRL, RELEASE)
        for _ in range(int(limit_us / poll_us)):
            state = await reg(JOB) >> 26 & 3
            if state != 1:
                break
            await self.p.wait(poll_us)
        if state != 2:
            raise Trouble(f"block {block}: the rewrite cannot be ended, JOB.CJ = {state}")

    async def get(self, pages, limit_us=1_000_000):
        """Pages into the scratch memory, each at the place of its plane. What is lost comes from its good copy."""
        stage, waited = {pg: 0 for pg in pages if pg not in self.lost}, 0
        while stage:
            later = False
            for lvl in sorted(set(stage.values())):
                for first, m, n in runs([(pg, self.scratch + 64 * (pg % self.planes)) for pg, l in sorted(stage.items()) if l == lvl]):
                    for pg, (st, info) in enumerate(await self.p.read(first << 12, m, n, user=lvl << 6), first):
                        if st in (R_OK, R_WORN):
                            del stage[pg]
                        elif st == R_AGAIN and info > lvl:
                            stage[pg] = info
                        elif st in (R_PENDING, R_HOT):
                            later = True
                        elif st == R_LOST:                      # nobody had read this one
                            del stage[pg]
                            self.lost.add(pg)
                            self.found.add(pg)
                        else:
                            raise Trouble(f"page {pg:x}: read status {st:x}/{info}")
            if later:
                waited += 10
                if waited > limit_us:
                    raise Trouble(f"pages {sorted(stage)}: nothing for {limit_us} us")
                await self.p.wait(10)
        for pg in self.lost.intersection(pages):
            good = self.backup(pg) if self.backup else None
            if good is None:
                raise Trouble(f"page {pg:x} is lost and there is no copy")
            await self.p.poke(self.scratch + 64 * (pg % self.planes), await self.p.beats(good, 64))

    # ------------------------------------------------------------ ADMIN commands
    async def admin(self, opcode, rest=0, n=1, user=ADMIN):
        """An ADMIN read of n pieces of 64 bytes, at most 256. None if the log is empty."""
        (st, info), = await self.p.read(rest << 8 | opcode, self.scratch + 64 * self.planes, 1, len=n - 1, user=user)
        if opcode == 0x04 and st == 3:
            return None
        if st:
            raise Trouble(f"ADMIN command {opcode:02x}, address {rest:x}: status {st:x}/{info}")
        return await self.p.beats(self.scratch + 64 * self.planes, n)

    async def bitmap(self, kind):
        """Blocks as (block of the plane, plane). 0: out of use for good, 1: should be written anew, 2: the same, and forget them."""
        bits = max(self.blocks * self.planes, 512)
        got = await self.admin(0x0A, kind, bits // 512)
        return {divmod(512 * i + b, self.planes) for i, x in enumerate(got) for b in range(512) if x >> b & 1}

    async def table(self, block, plane=0, n=1):
        """What the channel knows about n blocks, counted plane after plane: list of dicts."""
        words = await self.admin(0x20, 0x10000 + 8 * (block * self.planes + plane), 2 * n, MMIO)
        return [dict(retired=a >> 31 & 1, failed=a >> 30 & 1, blank=a >> 29 & 1, over=a >> 28 & 1, keep=a >> 27 & 1, busy=a >> 26 & 1, lost=a >> 24 & 3,
                     reads=a & 0xFFFFF, next=b >> 16 & 0x7FF, cycles=b & 0xFFFF) for a, b in zip(words[::2], words[1::2])]

    async def errors(self):
        """New entries of the HBF error log: (number, kind, code, info, physical block, page)."""
        newest, out = await self.p.reg(NERR), []
        first = max(self.seen + 1, newest - 63)
        if newest >= first:
            words = await self.admin(0x04, 1, 16)
            for k in range(first, newest + 1):
                e = words[(k - 1) % 64 // 4] >> 128 * ((k - 1) % 4) & (1 << 128) - 1
                w = [e >> 32 * i & 0xFFFFFFFF for i in range(4)]
                if w[0] == k:                   # else overwritten in the meantime
                    out.append((k, w[2] >> 27 & 15, w[2] >> 23 & 15, w[2] >> 20 & 7, w[3] >> 23 & 127, w[3] & 0x7FFFFF))
        self.seen = newest
        return out

    # ------------------------------------------------------------ interrupt
    async def service(self):
        """After an interrupt: clear the causes first, then read what happened, so that nothing new gets lost in between.
        Blocks with a lost page and blocks that are worn are written anew. Returns the causes and the log entries."""
        reg = self.p.reg
        cause = await reg(ISTAT) & await reg(IMASK)
        await reg(ISTAT, cause)
        new, known = await self.errors() if cause else [], set(self.found)
        self.found.clear()
        for number, kind, code, info, phys, page in new:
            self.note(f"log {number}: kind {kind}, code {code}/{info}, page {page:x}, physical block {phys}")
            if kind == E_READ and code == 4 and page not in known:
                self.lost.add(page)
        todo = {}
        for pg in self.lost:
            todo.setdefault(pg // (self.planes * self.rows), set()).add(pg % self.planes)
        # blocks that were read too often, needed many corrections or have lost a page: also those the log had no room for
        if cause & (1 << C_WORN | 1 << C_DROPPED):
            for block, plane in await self.bitmap(2):
                todo.setdefault(block, set()).add(plane)
        for block, planes in sorted(todo.items()):
            await self.refresh(block, planes)
        return cause, new


def failed(page, st, info):
    """Is this answer to a write what a failed program looks like? 0x7 for the page itself, then 0x6 info 2 for those behind it
    in the block. Everything else is no reason to try again: capacity gone (0x8, 0x1), or a mistake of the driver."""
    if st == W_FAIL or st == W_ORDER and info == 2:
        return True
    raise Trouble(f"page {page:x}: write status {st:x}/{info}")


def runs(items):
    """[(page, beat)] -> (first page, first beat, number): pieces that one job of the copy engine can do."""
    out = []
    for pg, m in items:
        if out and pg == out[-1][0] + out[-1][2] and m == out[-1][1] + 64 * out[-1][2]:
            out[-1][2] += 1
        else:
            out.append([pg, m, 1])
    return [tuple(r) for r in out]
