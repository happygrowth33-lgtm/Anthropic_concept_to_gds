"""Tests of the registers of the copy commands (dma_regs behind reg_cdc) against a model of what a program sees. Offsets and fields from docs/design/ctl.md, rules from the exchange with the DMA."""
import os
import random

import cocotb
from cocotb.triggers import ClockCycles, Timer, ValueChange

ID, SIZE, IRQ, STATE, SHARE, PAGE, WORD, TAG, GO, REFUSED, BUSY, DONE, ERR_PAGE, ERR_CODE, LOST, WIN = 0, 4, 8, 0xC, 0x10, 0x14, 0x18, 0x1C, 0x20, 0x24, 0x28, 0x2C, 0x30, 0x34, 0x38, 0x40
T_PROG, T_ERASE, T_READ, OPEN, LO, HI, ERASES = 0x50, 0x54, 0x58, 0x5C, 0x60, 0x64, 0x68
DQ = 4


class Bus:
    def __init__(self, dut):
        self.d, self.r = dut, random.Random(cocotb.RANDOM_SEED)
        self.cp = self.dn = self.er = 0

    async def start(self, a=1000, b=500):
        d = self.d
        d.a_half.value, d.b_half.value = a, b
        await Timer(6, "ns")                                    # the first reset is there from the beginning
        d.a_rst_n.value = d.b_rst_n.value = 1
        await Timer(3, "ns")
        d.a_rst_n.value = d.b_rst_n.value = 0
        await Timer(self.r.randrange(5000, 20000), "ps")
        d.b_rst_n.value = 1
        await Timer(self.r.randrange(0, 5000), "ps")
        d.a_rst_n.value = 1
        await ClockCycles(d.a_clk, 3)
        self.cp, self.dn, self.er = int(d.cp_n.value), int(d.dn_n.value), int(d.er_n.value)

    async def go(self, we, a, v=0, strb=15):
        d = self.d
        d.m_we.value, d.m_addr.value, d.m_wdata.value, d.m_strb.value = we, a, v, strb
        d.m_go.value = 1 - int(d.m_go.value)
        await ValueChange(d.m_done)
        return int(d.m_rdata.value)

    async def rd(self, a): return await self.go(0, a)
    async def wr(self, a, v): await self.go(1, a, v & 0xFFFFFFFF)

    def logs(self):
        """What has happened at the channels since the last call: commands taken, ends, errors."""
        d, out = self.d, []
        for name, n in (("cp", "cp"), ("dn", "dn"), ("er", "er")):
            to = int(getattr(d, f"{n}_n").value)
            out.append([int(getattr(d, f"{n}_log")[i % 32768].value) for i in range(getattr(self, n), to)])
            setattr(self, n, to)
        return out


def command(tag, win, lst, write, page, lane, word, count):
    return tag << 68 | win << 67 | lst << 66 | write << 65 | page << 43 | lane << 41 | word << 16 | count


@cocotb.test()
async def registers(dut):
    """Reset values, every bit of every register, holes, parts of words."""
    b = Bus(dut)
    nc = len(dut.cp_valid)
    await b.start()
    assert await b.rd(ID) == 0x444D4101 and await b.rd(SIZE) == DQ << 8 | nc
    for a in (IRQ, STATE, SHARE, REFUSED, BUSY, DONE, ERR_PAGE, ERR_CODE, LOST, WIN, WIN + 4): assert await b.rd(a) == 0, hex(a)
    assert await b.rd(GO) == (1 << nc) - 1
    assert int(dut.cfg_lo.value) == 0 and int(dut.cfg_hi.value) == 0, "after a reset a copy may touch no word"
    width = {IRQ: 5, SHARE: 8, PAGE: 27, WORD: 25, TAG: 24, T_PROG: 16, T_ERASE: 16, T_READ: 16, OPEN: 8, LO: 25, HI: 25, ERASES: 8}
    pins = {SHARE: dut.share, T_PROG: dut.cfg_t_prog, T_ERASE: dut.cfg_t_erase, T_READ: dut.cfg_t_read, OPEN: dut.cfg_open, LO: dut.cfg_lo, HI: dut.cfg_hi, ERASES: dut.cfg_erases}
    assert (await b.rd(T_PROG), await b.rd(T_ERASE), await b.rd(OPEN), await b.rd(ERASES)) == (1266, 46875, 64, 16)
    val = {}
    for _ in range(150):
        a = b.r.choice(list(width))
        v = b.r.choice([b.r.getrandbits(32), 1 << b.r.randrange(32), 0xFFFFFFFF, 0])
        strb = b.r.choice([15, 15, 15, b.r.randrange(15)])
        await b.go(1, a, v, strb)
        if strb == 15: val[a] = v & (1 << width[a]) - 1
        for k in b.r.sample(list(val), min(2, len(val))): assert await b.rd(k) == val[k], (hex(k), hex(val[k]))
        for k in pins:
            if k in val: assert int(pins[k].value) == val[k], hex(k)
    for a in (0x3C, 0x48, 0x4C, 0x6C, 0x7C, 0x80, 0x100, 0x1000, 0xFFFFC, 0x80 | ID, 0x80 | WIN):
        await b.wr(a, 0xFFFFFFFF)
        assert await b.rd(a) == 0, hex(a)
    assert int(dut.win_open.value) == 0
    assert await b.rd(PAGE) == val.get(PAGE, 0)


@cocotb.test()
async def commands(dut):
    """Random commands to random groups of channels, slow and quick ones: every channel named takes exactly the command that was written before GO, the rest is REFUSED;
    every answer and every error comes out once, in the order of its channel, an error before the answer of its command; errors that did not fit leave their bit."""
    b = Bus(dut)
    nc = len(dut.cp_valid)
    total = {"commands": 0, "refused": 0, "errors": 0, "lost": 0, "waited": 0}
    for lap, (pr, lo, hi, pe, burst, a, bb) in enumerate(((256, 5, 100, 0, 0, 1000, 500), (200, 5, 400, 60, 2, 1000, 500), (12, 20, 2000, 100, 3, 1000, 500), (256, 1, 1, 200, 3, 1000, 500), (60, 100, 3000, 30, 1, 1700, 430), (100, 5, 500, 90, 2, 500, 970), (256, 5, 60, 100, 1, 500, 970))):
        if str(lap) not in os.environ.get("PART", "0123456"): continue          # PART=6: only this lap
        dut.p_ready.value, dut.t_lo.value, dut.t_hi.value, dut.p_err.value, dut.burst.value = pr, lo, hi, pe, burst
        await b.start(a, bb)
        await b.wr(IRQ, 3)
        given = [[] for _ in range(nc)]                       # commands of each channel that have no answer yet, as the program knows it
        want, taken = [[] for _ in range(nc)], [[] for _ in range(nc)]
        ends, errs = [[] for _ in range(nc)], [[] for _ in range(nc)]
        heard, seen = [[] for _ in range(nc)], [[] for _ in range(nc)]
        tag, n, refused = 0, 0, 0

        def look():
            cp, dn, er = b.logs()
            for x in cp: taken[x >> 80].append(x & (1 << 76) - 1)
            for x in dn: ends[x >> 12].append(x & 0xFFF)
            for x in er: errs[x >> 28].append(x & 0xFFFFFFF)

        async def hear(all=False):
            """The program takes what is there: errors first."""
            while True:
                s = await b.rd(STATE)
                if s & 1: d = await b.rd(DONE)
                else: d = 0
                while (e := await b.rd(ERR_PAGE)) >> 31:
                    c = await b.rd(ERR_CODE)
                    seen[c >> 16 & 31].append((c & 15) << 24 | e & 0xFFFFFF)
                if d >> 31:
                    c, t, x = d >> 16 & 31, d >> 8 & 255, d & 15
                    assert t in given[c], f"channel {c}: answer for {t}, open are {given[c]}"
                    given[c].remove(t)
                    heard[c].append(t << 4 | x)
                    if x == 1: assert len(seen[c]) >= sum(h & 15 == 1 for h in heard[c]) or await b.rd(LOST) >> c & 1, f"channel {c}: an answer says error, but its error is not there yet"
                    continue
                if not all or not any(given): return
                assert dut.stop.value == 0
        for k in range(260):
            m = b.r.choice([1 << b.r.randrange(nc), b.r.getrandbits(nc), (1 << nc) - 1, 0xFFFF & (1 << nc) - 1])
            f = [b.r.getrandbits(z) for z in (1, 1, 1, 22, 2, 25, 16)]
            if b.r.random() < 0.8:                              # the well-behaved program: looks who can take it, then writes
                turns = 0
                while not (r := await b.rd(GO)):                # a place is free when its answer has been read, so the program reads while it waits
                    total["waited"] += 1
                    turns += 1
                    assert turns < 20000, f"lap {lap}, command {k}: GO shows no room for ever, open are {[len(g) for g in given]}"
                    await hear()
                m &= r
            for a_, v in b.r.sample([(PAGE, f[0] << 26 | f[1] << 25 | f[2] << 24 | f[4] << 22 | f[3]), (WORD, f[5]), (TAG, tag << 16 | f[6])], 3): await b.wr(a_, v)
            fields = [await b.rd(PAGE), await b.rd(WORD), await b.rd(TAG)]
            written = fields == [f[0] << 26 | f[1] << 25 | f[2] << 24 | f[4] << 22 | f[3], f[5], tag << 16 | f[6]]
            await b.wr(GO, m)
            no = await b.rd(REFUSED)
            await b.wr(REFUSED, no)
            assert no & ~m == 0
            r = await b.rd(GO)
            now = [len(given[c]) + ((m & ~no) >> c & 1) for c in range(nc)]             # commands whose answer the program has not read
            assert r in (0, sum((now[c] < DQ) << c for c in range(nc))), f"lap {lap}, command {k}: GO shows room {r:08x}, but open are {now}"
            for c in range(nc):
                if (m & ~no) >> c & 1:
                    assert written, "the command was given to a channel although its fields could not be written: an old command is repeated"
                    given[c].append(tag)
                    want[c].append(command(tag, *f))
                    assert len(given[c]) <= DQ, f"channel {c} has {len(given[c])} commands"
            refused += bin(no).count("1")
            n += bin(m & ~no).count("1")
            tag = (tag + 1) % 256
            if b.r.random() < 0.6: await hear()
            if b.r.random() < 0.05: await ClockCycles(dut.b_clk, b.r.randrange(3000))
        await hear(True)
        await ClockCycles(dut.b_clk, 200)
        await hear()
        look()
        lost = await b.rd(LOST)
        for c in range(nc):
            assert taken[c] == want[c], f"channel {c} took {len(taken[c])} commands, expected {len(want[c])}; first difference {next(((hex(x), hex(y)) for x, y in zip(taken[c], want[c]) if x != y), None)}"
            assert heard[c] == ends[c], f"channel {c}: answers {heard[c]}, expected {ends[c]}"
            if lost >> c & 1:
                it = iter(errs[c])
                assert all(e in it for e in seen[c]) and len(seen[c]) < len(errs[c]), f"channel {c}: LOST, but the errors that came are no part of all in their order"
            else: assert seen[c] == errs[c], f"channel {c}: errors {[hex(x) for x in seen[c]]}, expected {[hex(x) for x in errs[c]]}"
        assert await b.rd(BUSY) == 0 and await b.rd(GO) == (1 << nc) - 1 and int(dut.irq.value) == 0
        await b.wr(LOST, lost)
        assert await b.rd(LOST) == 0
        assert int(dut.e_hold.value) == 0, f"lap {lap}: a command changed or went away before its channel had taken it, {int(dut.e_hold.value)} times"
        assert int(dut.e_bus.value) == 0, f"lap {lap}: the register bus was ready without a request, {int(dut.e_bus.value)} times, last at {int(dut.e_bus_t.value)} ps"
        total["commands"] += n
        total["refused"] += refused
        total["errors"] += sum(map(len, errs))
        total["lost"] += bin(lost).count("1")
    dut._log.info(f"NUMBER dma_regs: {total}")


@cocotb.test()
async def one_command(dut):
    """What one command costs: cycles of the controller for its registers; a channel that takes nothing does not stop the program for good and its command is not changed."""
    b = Bus(dut)
    dut.p_ready.value, dut.t_lo.value, dut.t_hi.value, dut.p_err.value = 256, 5, 10, 0
    await b.start()
    t0 = int(dut.cyc.value)
    for a, v in ((PAGE, 1 << 26 | 0x123), (WORD, 0x456), (TAG, 0x70010), (GO, 1)): await b.wr(a, v)
    t1 = int(dut.cyc.value)
    dut._log.info(f"NUMBER copy command: 4 registers through the clock crossing in {(t1 - t0) // 2} cycles of 2 ns")
    # one channel takes nothing: its command stays, the fields of the next one must not get into it, nor be lost in silence
    dut.p_ready.value = 0
    await b.wr(GO, 2)
    first = command(7, 1, 0, 0, 0x123, 0, 0x456, 0x10)
    for a, v in ((PAGE, 0x999), (WORD, 0x888), (TAG, 0x80020)): await b.wr(a, v)
    await b.wr(GO, 4)
    no = await b.rd(REFUSED)
    assert int(dut.cp_d.value) == first
    if no & 4: assert True                                      # refused: the program knows
    dut.p_ready.value = 256
    await ClockCycles(dut.b_clk, 100)
    if no & 4: await b.wr(GO, 4)                                # and gives the same command once more, as its page says ("a channel without room is left out, see REFUSED")
    await ClockCycles(dut.b_clk, 100)
    cp, _, _ = b.logs()
    assert (cp[-1] >> 80, cp[-1] & (1 << 76) - 1) == (2, command(8, 0, 0, 0, 0x999, 0, 0x888, 0x20)), f"GO again after a refusal sends {cp[-1] & (1 << 76) - 1:x}: the fields that were written in between are gone and nobody was told"


@cocotb.test()
async def windows(dut):
    """A window is open for exactly the cycles written, says how long still, never too much; shutting at once; both windows; the note that it has shut; interrupts by their masks."""
    b = Bus(dut)
    nw = len(dut.win_open)
    await b.start()
    for k in range(40):
        w = b.r.randrange(nw)
        n = b.r.choice([1, 2, 63, 64, 65, b.r.randrange(1, 5000), b.r.randrange(4000, 20000)])
        await b.wr(STATE, 0x18)
        await b.wr(IRQ, 8 << w)
        await b.wr(WIN + 4 * w, n)
        t = int(dut.op_t[w].value)
        k2 = b.r.randrange(3)
        end = n
        if k2 == 1 and n > 1500:                                # shut before its time
            await ClockCycles(dut.b_clk, b.r.randrange(1000))
            await b.wr(WIN + 4 * w, 0)
            await ClockCycles(dut.b_clk, 3)
            assert not int(dut.win_open.value) >> w & 1 and await b.rd(WIN + 4 * w) == 0
            end = None
        else:
            while int(dut.win_open.value) >> w & 1:
                left = t + n - int(dut.cyc.value)
                c = int(dut.win_close_in.value) >> 16 * w & 0xFFFF
                assert c <= max(left, 0) // 64 + 1 and c >= (left - 2) // 64 - 1, (c, left)
                assert 64 * c <= left + 2, f"promises {64 * c} cycles, {left} are left"
                await ClockCycles(dut.b_clk, b.r.randrange(1, 300))
            await ClockCycles(dut.b_clk, 3)
        if end: assert int(dut.cl_t[w].value) - int(dut.op_t[w].value) == n, f"open for {int(dut.cl_t[w].value) - int(dut.op_t[w].value)} cycles, written {n}"
        await ClockCycles(dut.b_clk, 3)
        assert await b.rd(STATE) & 0x18 == 8 << w and int(dut.irq.value) == 1
        await b.wr(STATE, 8 << w)
        await ClockCycles(dut.b_clk, 3)
        assert int(dut.irq.value) == 0
    # long ones: all ones as long as it is at least 65,535 units
    for n in (65535 * 64 + 10000, 0xFFFFFFFF, 65535 * 64 - 100, 1 << 22, (1 << 22) + 63):
        await b.wr(WIN, n)
        c, left = int(dut.win_close_in.value) & 0xFFFF, int(dut.op_t[0].value) + n - int(dut.cyc.value)
        assert (c == 0xFFFF) == (left >= 65535 * 64) or abs(left - 65535 * 64) < 4, (n, c, left)
        assert 64 * c <= left + 2
        assert abs(await b.rd(WIN) - left) < 60
        await b.wr(WIN, 0)
        await ClockCycles(dut.b_clk, 2)
    assert int(dut.e_win.value) == 0


@cocotb.test()
async def reset_any_time(dut):
    """Both sides are put into reset in the middle of everything: nothing of before is left."""
    b = Bus(dut)
    nc = len(dut.cp_valid)
    dut.p_ready.value, dut.t_lo.value, dut.t_hi.value, dut.p_err.value, dut.burst.value = 40, 5, 300, 100, 3
    for k in range(20):
        await b.start(b.r.choice([1000, 700, 1300]), b.r.choice([500, 480, 900]))
        assert await b.rd(GO) == (1 << nc) - 1 and await b.rd(BUSY) == 0 and await b.rd(DONE) == 0 and await b.rd(ERR_PAGE) == 0 and await b.rd(LOST) == 0 and await b.rd(WIN) == 0

        async def busy():
            while True:
                for a, v in ((PAGE, b.r.getrandbits(27)), (WORD, 5), (TAG, 0x10001), (GO, b.r.getrandbits(nc)), (WIN, 3000)): await b.wr(a, v)
                await b.rd(DONE)
        t = cocotb.start_soon(busy())
        await Timer(b.r.randrange(200, 8000), "ns")
        t.cancel()
        dut.a_rst_n.value = dut.b_rst_n.value = 0
        await Timer(5, "ns")
        assert int(dut.cp_valid.value) == 0 and int(dut.win_open.value) == 0
        dut.v.value = 0
        dut.m_was.value = int(dut.m_go.value)
        await Timer(1, "ns")
