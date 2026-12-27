"""Tests of the frame of the controller: ctl_core with memories, map, debugger, watchdog, serial line, pins, register bus. Numbers and addresses from docs/design/ctl.md."""
import os
import random

import cocotb
from cocotb.triggers import RisingEdge, Timer

import check_isa
import frame_map
from bench import Bench, WORK
from puppet import JUMP, Puppet
from rand_prog import Prog
from tools import link

ROM, RAM = 0x02000000, 0x10000000


def asm(name, text, base=RAM, data=None):
    p = os.path.join(WORK, f"{name}.S")
    with open(p, "w") as f: f.write(text)
    return link(WORK, name, [p], base, data)


def boot():
    """A ROM of the bench: straight into the RAM."""
    return asm("jump", JUMP, ROM)[0]


@cocotb.test()
async def program(dut):
    """Random programs with interrupts and holes in the whole frame: every instruction as in the model, the RAM at the end too."""
    b = Bench(dut)
    n = 0
    for k in range(3):
        p = Prog(b.r.getrandbits(32), 700, RAM + 0x1A000, RAM + 0x1C000, holes=(0x10, 0x40, 0x10020000, 0x02001000, 0x03002000, 0x0FFFFF80, 0x21000000, 0x11000000), ack=(RAM + 0x1FFFC, 0x7FFF0000),
                 done=RAM + 0x1D800)
        image, sym = asm(f"prog{k}", p.text(), RAM)
        dut.irq_p.value = 0
        await b.start(boot(), image)
        dut.tr_on.value = 1
        dut.irq_p.value = b.r.choice([0, 100, 600])
        await b.flag(RAM + 0x1D800, 400000)
        dut.irq_p.value = 0
        await b.cycles(10)                                      # the word stands in the RAM before its instruction has retired
        dut.tr_on.value = 0
        await b.cycles(2)
        dut.dump.value = 1
        await Timer(1, "ps")
        dut.dump.value = 0
        a, t, i, h = check_isa.check(image, f"{WORK}/trace.txt", f"{WORK}/dump.hex", hart=0, dev=(), rom=boot(), start=ROM + 0x80, regs=frame_map.Map(pkt=False))
        n += a
        dut._log.info(f"NUMBER program {k}: {a} instructions, {t} exceptions, {i} interrupts as in the model")
    b.check()


async def lockstep(b, dut, text, name, done, limit, regs=None, holes=(), rom=None):
    """Runs a program in the frame and on the model."""
    image, sym = asm(name, text, RAM)
    await b.start(rom or boot(), image)
    dut.tr_on.value = 1
    await b.flag(done, limit)
    await b.cycles(10)
    dut.tr_on.value = 0
    await b.cycles(2)
    dut.dump.value = 1
    await Timer(1, "ps")
    dut.dump.value = 0
    return check_isa.check(image, f"{WORK}/trace.txt", f"{WORK}/dump.hex", hart=0, dev=(), rom=rom or boot(), start=ROM + 0x80, regs=regs)


@cocotb.test()
async def regions(dut):
    """Every region, size, border and hole of the map: value or fault as the model of the map says, none hangs."""
    b = Bench(dut)
    await Timer(1, "ns")                                        # p_... have their values only after the first instant
    kinds, n, bus = {}, 0, {}                                   # what stands behind the register bus stays from program to program
    for k in range(3):
        dut.rb_lat.value = b.r.choice([0, 3, 20])
        m = frame_map.Map(strap=0, wd=int(dut.p_wd.value), uart_div=int(dut.p_div.value), pkt=bool(int(dut.p_pkt.value)))
        m.bus = bus
        a, t, i, h = await lockstep(b, dut, frame_map.program(b.r.getrandbits(32), 1200, m, RAM + 0x1D800), f"regions{k}", RAM + 0x1D800, 400000, m)
        n += a
        for w, c in m.seen.items(): kinds[w] = kinds.get(w, 0) + c
        # everything that the register bus has seen is what the model did
    dut._log.info(f"NUMBER regions: {n} instructions in lockstep, accesses {kinds}")
    b.check()


# registers of the frame, docs/design/ctl.md
SYS, TIMER, UART, BUS = 0x03000000, 0x02040000, 0x03001000, 0x30000000
ID, CONF, SCRATCH, RESTART, WD_LIMIT, WD_FEED, WD_STATE, LINES = (SYS + 4 * i for i in range(8))
PIN_OUT, PIN_IN, PIN_HEAT = (lambda s, o=o: SYS + 0x40 + 16 * s + o for o in (0, 4, 8))
SOFT, CMP_LO, CMP_HI, TIME_LO, TIME_HI = TIMER, TIMER + 0x4000, TIMER + 0x4004, TIMER + 0xBFF8, TIMER + 0xBFFC
U_DATA, U_STATE, U_DIV, U_IRQ = (UART + 4 * i for i in range(4))
KEY = 0x600D
ALL_IRQ = 0x7FFF0888


async def settle(p, n=1, limit=3000):
    """Interrupts that have been taken, at least n."""
    got = []
    for _ in range(0, limit, 20):
        got += p.irqs()
        if len(got) >= n: return got
        await p.b.cycles(20)
    raise AssertionError(f"{n} interrupts expected, taken: {got}")


@cocotb.test()
async def interrupts(dut):
    """Every line alone, all lines together in the order of their rank, masks, sleep and waking; time from the pin to the handler."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    lat = []
    lines = list(range(15))
    b.r.shuffle(lines)
    for sleep in (False, True):
        for n in lines:
            await p.do("mie", v=ALL_IRQ)
            await p.do("ie", v=8)
            if sleep:
                for op in ("wfi",): p_task = cocotb.start_soon(p.do("wfi"))
                await b.until(lambda: int(dut.sleeping.value) == 1, 500, 5, "sleep")
            else: await b.cycles(b.r.randrange(20))
            dut.irq_py.value = 1 << n
            t0 = b.cyc()
            got = await settle(p)
            lat.append(int(dut.int_t.value) - t0)
            assert [c for c, _ in got] == [16 + n], f"line {n}: {got}"
            await b.cycles(200)
            assert not p.irqs(), "the line is masked, no second interrupt"
            assert await p.rd(LINES) & 0x7FFF == 1 << n
            dut.irq_py.value = 0
            if sleep: await p_task
            await b.cycles(5)
            assert await p.rd(LINES) & 0x7FFF == 0
    dut._log.info(f"NUMBER interrupt: from the pin to the first instruction of the handler done {min(lat)} to {max(lat)} cycles of 2 ns, half of them out of sleep")
    # a masked line, then the global switch
    await p.do("ie", v=8)
    for n in b.r.sample(range(15), 5):
        await p.do("mie", v=ALL_IRQ & ~(1 << 16 + n))
        dut.irq_py.value = 1 << n
        await b.cycles(100)
        assert not p.irqs()
        await p.do("ie", v=0)
        await p.do("mie", v=ALL_IRQ)
        await b.cycles(100)
        assert not p.irqs()
        v, _, _ = await p.do("wfi")                                                 # an enabled line is up: sleep ends at once although the switch is off
        await p.do("ie", v=8)
        assert [c for c, _ in await settle(p)] == [16 + n]
        dut.irq_py.value = 0
        await b.cycles(5)
    # rank: fast lines from the lowest number on, then serial line, soft, timer
    for _ in range(6):
        await p.do("ie", v=0)
        await p.do("mie", v=ALL_IRQ)
        some = b.r.sample(range(15), b.r.randrange(1, 15))
        dut.irq_py.value = sum(1 << n for n in some)
        await p.wr(SOFT, 1)
        await p.wr(U_IRQ, 2)                                                        # room for a byte to send: up at once
        await p.wr(CMP_HI, 0)
        await p.wr(CMP_LO, 0)
        await b.cycles(10)
        assert (await p.do("mip"))[0] == sum(1 << 16 + n for n in some) | 0x888
        await p.do("ie", v=8)
        got = await settle(p, len(some) + 3)
        assert [c for c, _ in got] == [16 + n for n in sorted(some)] + [11, 3, 7], got
        dut.irq_py.value = 0
        await p.wr(SOFT, 0)
        await p.wr(U_IRQ, 0)
        await p.wr(CMP_HI, 0xFFFFFFFF)
        await b.cycles(5)
    assert (await p.do("mip"))[0] == 0
    b.check()


@cocotb.test()
async def timer(dut):
    """The time runs with the clock, also over the border of its two words; the interrupt comes when it has reached the mark and stays until the mark moves."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    t0, c0 = await p.rd(TIME_LO), b.cyc()
    await b.cycles(1000)
    t1, c1 = await p.rd(TIME_LO), b.cyc()
    assert abs((t1 - t0) - (c1 - c0)) < 40, (t1 - t0, c1 - c0)
    await p.wr(TIME_HI, 5)
    await p.wr(TIME_LO, 0xFFFFFF00)
    await b.cycles(600)
    assert await p.rd(TIME_HI) == 6 and await p.rd(TIME_LO) < 2000
    await p.do("ie", v=8)
    for _ in range(5):
        now = await p.rd(TIME_LO)
        mark = now + b.r.randrange(200, 2000)
        await p.wr(CMP_HI, 0xFFFFFFFF)
        await p.wr(CMP_LO, mark)
        await p.wr(CMP_HI, 6)
        await p.do("mie", v=1 << 7)
        got = await settle(p, 1, 6000)
        after = await p.rd(TIME_LO)
        assert got[0][0] == 7 and after >= mark
        t = int(dut.int_t.value)
        c0, now, c = b.cyc(), await p.rd(TIME_LO), b.cyc()          # the time was `now` somewhere between c0 and c
        assert t >= c0 - (now - mark) and t - (c - (now - mark)) < 60, f"the interrupt came at the wrong time: {t}, {c0}..{c}, {now}, {mark}"
        assert (await p.do("mip"))[0] == 1 << 7
        await p.wr(CMP_HI, 7)
        await b.cycles(5)
        assert (await p.do("mip"))[0] == 0
    b.check()


@cocotb.test()
async def serial(dut):
    """Bytes in both directions at two speeds, all values, both at once; queues full, a wrong stop bit, the interrupt."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    for div in (16, 7):
        await p.wr(U_DIV, div)
        dut.u_div.value = div
        out, back = b.r.randbytes(60), b.r.randbytes(60)
        start = int(dut.u_n.value)
        rx = cocotb.start_soon(b.uart_send(back))
        got, i, t0 = [], 0, b.cyc()
        while len(got) < len(back) or i < len(out):                 # four reads at a time: single commands are slower than the line
            s, *d = [v for v, _, _ in await p.run([("lw", U_STATE, 0)] + [("lw", U_DATA, 0)] * 4)]
            got += [v & 0xFF for v in d if v >> 31]
            if s & 2 and i < len(out):
                await p.wr(U_DATA, out[i], b.r.choice(["sb", "sw", "sh"]))
                i += 1
            assert b.cyc() - t0 < 100000, f"{len(got)} of {len(back)} bytes came, {i} sent, state {s:x}"
        await rx
        assert bytes(got) == back, (bytes(got).hex(), back.hex())
        await b.until(lambda: int(dut.u_n.value) - start == len(out), 20000)
        assert b.uart_got(start) == out
        s = await p.rd(U_STATE)
        assert s & 0x701 == 0 and s & 6 == 6, f"state {s:x}"
    assert (await p.do("lw", U_DATA))[0] >> 31 == 0                                   # nothing there
    # queues: 16 on the way out and 1 being sent, 8 on the way in; what is too much is lost and leaves its bit
    await p.wr(U_DIV, 150)
    dut.u_div.value = 150
    start = int(dut.u_n.value)
    r = await p.run([("sw", U_DATA, 0x41 + i) for i in range(24)] + [("lw", U_STATE, 0)])
    assert r[-1][0] >> 9 & 1 and not r[-1][0] >> 1 & 1, f"state {r[-1][0]:x}: bytes were lost and there is no room"
    await b.until(lambda: await_quiet(b, start), 60000, 2000)
    sent = b.uart_got(start)
    assert sent == bytes(0x41 + i for i in range(len(sent))) and len(sent) in (17, 18), sent
    await p.wr(U_DIV, 16)
    dut.u_div.value = 16
    await p.wr(U_STATE, 0x700)
    await b.uart_send(bytes(range(0x61, 0x6B)))
    s = await p.rd(U_STATE)
    assert s & 0x701 == 0x101, f"state {s:x}"
    got = [(await p.rd(U_DATA)) for _ in range(9)]
    assert [g & 0xFF for g in got[:8]] == list(range(0x61, 0x69)) and all(g >> 31 for g in got[:8]) and got[8] >> 31 == 0
    await p.wr(U_STATE, 0x100)
    assert (await p.rd(U_STATE)) & 0x701 == 0
    await b.uart_send(b"x", bad=True)
    await b.cycles(200)
    s = await p.rd(U_STATE)
    assert s & 0x400, f"wrong stop bit: state {s:x}"
    await p.wr(U_STATE, 0x400)
    while (await p.rd(U_STATE)) & 1: await p.rd(U_DATA)
    await p.wr(U_IRQ, 1)
    await p.do("mie", v=1 << 11)
    await p.do("ie", v=8)
    assert not p.irqs()
    await b.uart_send(b"y")
    assert [c for c, _ in await settle(p)] == [11]
    assert await p.rd(U_DATA) & 0xFF == ord("y")
    b.check()


def await_quiet(b, start):
    """Nothing has come over the line since the last look."""
    n = int(b.d.u_n.value)
    was, b.last = getattr(b, "last", None), (start, n)
    return was == (start, n)


@cocotb.test()
async def watchdog(dut):
    """Fed in time it is silent; the first limit calls the program, the second one in a row the world outside; it runs while the processor sleeps or waits for a dead register."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    assert await p.rd(WD_LIMIT) == 0 and int(dut.hang.value) == 0
    await b.cycles(3000)
    assert await p.rd(WD_FEED) == 0, "off: it does not count"
    await p.wr(WD_LIMIT, 1000)
    for _ in range(6):
        await b.cycles(b.r.randrange(400, 800))
        c = await p.rd(WD_FEED)
        assert 300 < c < 1000
        await p.wr(WD_FEED, KEY)
        assert await p.rd(WD_FEED) < 60
    for k in (0x1234, 0, 0xFFFFFFFF, KEY ^ 1, KEY ^ 1 << 31, ~KEY & 0xFFFFFFFF):       # not the key: the count goes on from where it was
        await p.wr(WD_FEED, KEY)
        await b.cycles(300)
        c = await p.rd(WD_FEED)
        await p.do("sw", WD_FEED, k)
        assert await p.rd(WD_FEED) >= c > 290, f"{k:08x} feeds the watchdog"
    assert not p.irqs() and int(dut.hang.value) == 0
    await p.wr(WD_FEED, KEY)
    t0 = b.cyc()
    got = await settle(p, 1, 3000)
    t = int(dut.int_t.value) - t0
    assert got[0][0] == 31 and 900 < t < 1100, (got, t)
    assert int(dut.hang.value) == 0
    # the handler has taken the call back: again a call, no alarm outside
    got = await settle(p, 1, 3000)
    assert got[0][0] == 31 and int(dut.hang.value) == 0
    # nobody takes the call back: the alarm comes one limit after the call. Feeding does not help then: the call stands until it is taken back
    await p.wr(WD_FEED, KEY)
    t0 = b.cyc()
    ack = b.word(p.sym["nmi_ack"])
    b.poke(p.sym["nmi_ack"], 0x00000013)
    await b.until(lambda: int(dut.hang.value) == 1, 5000, 1, "hang")
    t = b.cyc() - t0
    assert 1900 < t < 2100, t
    dut._log.info(f"NUMBER watchdog of 1000 cycles: the program is called after 1 limit, `hang` rises after {t} cycles when it does not answer")
    b.poke(p.sym["nmi_ack"], ack)
    s = await p.rd(WD_STATE)
    assert s & 2 and int(dut.hang.value) == 1, f"state {s}"
    p.irqs()
    # only the call is taken back: the alarm outside stays, also when the next limit passes
    await p.wr(WD_STATE, 1)
    for _ in range(30):
        assert int(dut.hang.value) == 1, "the alarm has gone without anybody clearing it"
        await b.cycles(100)
    await p.wr(WD_LIMIT, 0)
    await p.wr(WD_STATE, 3)
    await b.cycles(3)
    assert int(dut.hang.value) == 0 and await p.rd(WD_STATE) == 0
    b.check()


@cocotb.test()
async def pins(dut):
    """Pins of the base dies: what the program sets, what it sees, what stays noted until it is cleared, the two interrupts."""
    b = Bench(dut)
    p = Puppet(b)
    await Timer(1, "ns")                                                               # before it the parameters read 0
    n = int(dut.p_nstk.value)
    dut.st_ready.value = 0
    dut.st_cattrip.value = 0
    dut.st_temp.value = 0
    await p.start()
    assert int(dut.st_resetsb_n.value) == 0 and int(dut.st_resetbd_n.value) == 0 and int(dut.st_refclk_en.value) == 0, "after a reset the base dies are held"
    want = [0] * n
    for _ in range(12):
        s = b.r.randrange(n)
        want[s] = b.r.getrandbits(11) & 0x7F7
        await p.wr(PIN_OUT(s), want[s] | b.r.getrandbits(32) & 0xFFFFF808)
        await b.cycles(2)
        for k in range(n):
            w = want[k]
            assert (int(dut.st_resetsb_n.value) >> k & 1, int(dut.st_resetbd_n.value) >> k & 1, int(dut.st_refclk_en.value) >> k & 1, int(dut.st_strap.value) >> 4 * k & 15, int(dut.st_chipid.value) >> 3 * k & 7) == (w & 1, w >> 1 & 1, w >> 2 & 1, w >> 4 & 15, w >> 8), (k, hex(w))
            assert await p.rd(PIN_OUT(k)) == w
    await p.do("ie", v=8)
    for s in range(n):
        o = 1 - s if n == 2 else (s + 1) % n
        dut.st_ready.value = 1 << s
        await b.cycles(6)
        assert await p.rd(PIN_IN(s)) & 0xF == 1 and await p.rd(PIN_IN(o)) & 0xF == 0
        for t in (1, 3, 2, 0):                                                        # a code that changes one bit at a time
            dut.st_temp.value = t << 2 * s
            await b.cycles(6)
            assert (await p.rd(PIN_IN(s))) >> 2 & 3 == t
        # loss of READY
        await p.wr(PIN_IN(s), 0x70000)
        await p.wr(PIN_HEAT(s), 8)
        await p.do("mie", v=ALL_IRQ)
        assert not p.irqs()
        dut.st_ready.value = 0
        await b.cycles(3)
        dut.st_ready.value = 1 << s                                                   # short: the note stays
        assert [c for c, _ in await settle(p)] == [16 + 4]
        assert await p.rd(PIN_IN(s)) >> 17 & 1 and await p.rd(PIN_IN(s)) & 1
        await p.wr(PIN_IN(s), 1 << 17)
        await b.cycles(5)
        assert await p.rd(LINES) & 0x7FFF == 0 and not await p.rd(PIN_IN(s)) >> 17 & 1
        # CATTRIP
        await p.wr(PIN_HEAT(s), 4)
        await p.do("mie", v=ALL_IRQ)
        dut.st_cattrip.value = 1 << s
        await b.cycles(4)
        dut.st_cattrip.value = 0
        assert [c for c, _ in await settle(p)] == [16 + 5]
        await p.wr(PIN_IN(s), 1 << 16)
        await b.cycles(5)
        assert await p.rd(LINES) & 0x7FFF == 0
        # a level of heat
        await p.wr(PIN_HEAT(s), 2)
        await p.do("mie", v=ALL_IRQ)
        dut.st_temp.value = 1 << 2 * s
        await b.cycles(50)
        assert not p.irqs()
        await p.wr(PIN_IN(s), 1 << 18)
        for t, n_irq in ((0, 0), (2, 1), (3, 1), (1, 0), (2, 1)):
            await p.do("ie", v=0)
            dut.st_temp.value = t << 2 * s
            await b.cycles(6)
            assert (await p.rd(LINES)) >> 5 & 1 == n_irq, (t, n_irq)
            await p.do("mie", v=ALL_IRQ)
            await p.do("ie", v=8)
            await b.cycles(20)
            assert [c for c, _ in p.irqs()] == [16 + 5] * n_irq
        assert (await p.rd(PIN_IN(s))) >> 18 & 3 == 3, "the highest one stays noted"
        dut.st_temp.value = 1 << 2 * s
        await b.cycles(6)
        await p.wr(PIN_IN(s), 1 << 18)
        assert (await p.rd(PIN_IN(s))) >> 18 & 3 == 1
        # from 1 to 2 both wires change; the clock edge falls between them: nobody has ever seen 3
        for t, half in ((2, 3), (1, 0), (2, 0), (1, 3)):
            dut.st_temp.value = half << 2 * s
            await b.cycles(1)
            dut.st_temp.value = t << 2 * s
            await b.cycles(8)
            assert (await p.rd(PIN_IN(s))) >> 2 & 3 == t
        assert (await p.rd(PIN_IN(s))) >> 18 & 3 == 2, "the highest temperature seen is one that was never there (the two wires are not one number)"
        dut.st_temp.value = 1 << 2 * s
        await p.wr(PIN_HEAT(s), 0)
        dut.st_temp.value = 0
        dut.st_ready.value = 0
        await b.cycles(6)
    b.check()


@cocotb.test()
async def debugger(dut):
    """JTAG: code of the part, halt and go on, registers, memory of every size, faults, single steps, breakpoints of both kinds, halt out of sleep, reset of the processor by the probe, loading and starting a program."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    j = b.j
    await j.reset()
    assert await j.idcode() == int(await j.idcode()) and await j.idcode() & 1, "the lowest bit of a code is 1"
    code = await j.idcode()
    c = await j.dtmcs()
    assert c & 15 == 1 and c >> 4 & 63 == 7, f"dtmcs {c:x}"
    await j.on()
    s = await j.rd(j.DMSTATUS)
    assert s & 15 == 2 and s >> 11 & 1, f"dmstatus {s:x}"
    # memory while the program runs
    a = RAM + 0x18000
    w = [b.r.getrandbits(32) for _ in range(40)]
    assert await j.mem_write(a, w) == 0
    assert b.words(a, 40) == w
    got, e = await j.mem_read(a, 40)
    assert e == 0 and got == w
    for k in range(12):
        size = b.r.randrange(3)
        at = b.r.randrange(160 >> size) << size
        v = b.r.getrandbits(8 << size)
        assert await j.mem_write(a + at, [v], size) == 0
        m = ((1 << (8 << size)) - 1) << 8 * (at & 3)
        w[at >> 2] = w[at >> 2] & ~m | v << 8 * (at & 3) & m
        got, e = await j.mem_read(a + at, 1, size)
        assert e == 0 and got[0] & (1 << (8 << size)) - 1 == v, (hex(at), size, hex(v), [hex(g) for g in got])
    assert b.words(a, 40) == w
    assert (await j.mem_read(0x21000000))[1] == 2 and await j.mem_write(0x04000000, [1]) == 2, "a hole is an error for the probe too"
    assert (await j.mem_read(SYS))[0][0] == 0x43544C01
    # halt, registers, go on
    for sleep in (False, True):
        if sleep:
            await p.do("mie", v=1 << 20)
            t = cocotb.start_soon(p.do("wfi"))
            await b.until(lambda: int(dut.sleeping.value) == 1, 500, 5)
        await j.halt()
        n0 = int(dut.n_insn.value)
        await b.cycles(100)
        pc = await j.reg(0x7B1)
        assert RAM <= pc < RAM + 0x260, hex(pc)
        x = {}
        for k in b.r.sample(range(1, 32), 8):
            x[k] = await j.reg(0x1000 + k)
        assert await j.reg(0x1000 + 18) == 0x10000000 + 0x10000 + 16 * 1024                # s2 of the program
        for k in (5, 31):
            v = b.r.getrandbits(32)
            await j.reg(0x1000 + k, v)
            assert await j.reg(0x1000 + k) == v
            await j.reg(0x1000 + k, x.get(k, 0))
        assert await j.reg(0x301) >> 30 == 1                                         # misa: 32 bits
        await j.resume()
        if sleep:
            dut.irq_py.value = 1 << 4
            await t
            dut.irq_py.value = 0
        r = await p.run([("sw", a, 77), ("lw", a, 0)])
        assert r[1][0] == 77
    # single steps: every step is one instruction
    await j.halt()
    dcsr = await j.reg(0x7B0)
    await j.reg(0x7B0, dcsr | 4)
    last = await j.reg(0x7B1)
    for _ in range(5):
        await j.wr(j.DMCONTROL, 0x40000001)
        await j.wr(j.DMCONTROL, 1)
        for _ in range(50):
            if await j.rd(j.DMSTATUS) >> 9 & 1: break
        pc = await j.reg(0x7B1)
        assert p.sym["main"] <= pc <= p.sym["main"] + 4 and pc != last, (hex(last), hex(pc))
        assert (await j.reg(0x7B0)) >> 6 & 7 == 4, "cause: step"
        last = pc
    await j.reg(0x7B0, dcsr)
    # breakpoint of the circuit on the store instruction of the program, then one in the memory
    if "o_sw" not in p.sym: raise AssertionError("symbols")
    await j.reg(0x7A0, 0)
    await j.reg(0x7A2, p.sym["o_sw"])
    await j.reg(0x7A1, 2 << 28 | 1 << 27 | 1 << 12 | 1 << 6 | 1 << 2)
    await j.resume()
    t = cocotb.start_soon(p.do("sw", a, 0x1234))
    for _ in range(100):
        if await j.rd(j.DMSTATUS) >> 9 & 1: break
    assert await j.reg(0x7B1) == p.sym["o_sw"] and (await j.reg(0x7B0)) >> 6 & 7 == 2, "stops at the breakpoint"
    await j.reg(0x7A1, 2 << 28 | 1 << 27)
    await j.resume()
    await t
    old = b.word(p.sym["o_lw"])
    await j.halt()
    await j.mem_write(p.sym["o_lw"], [0x00100073])
    await j.reg(0x7B0, dcsr | 1 << 15)
    await j.resume()
    t = cocotb.start_soon(p.do("lw", a))
    for _ in range(100):
        if await j.rd(j.DMSTATUS) >> 9 & 1: break
    assert await j.reg(0x7B1) == p.sym["o_lw"] and (await j.reg(0x7B0)) >> 6 & 7 == 1, "stops at ebreak"
    await j.mem_write(p.sym["o_lw"], [old])
    await j.resume()
    assert (await t)[0] == 0x1234
    # a load that waits for a dead register: the probe still gets the memory afterwards, and the processor
    dut.rb_dead.value = 1
    t = cocotb.start_soon(p.do("lw", BUS))
    await j.halt()
    assert (await j.mem_read(a))[0][0] == 0x1234
    await j.resume()
    v, e, c = await t
    assert e == 5
    dut.rb_dead.value = 0
    await b.cycles(50)
    # the probe resets the processor alone: pins and time stay
    await p.wr(PIN_OUT(0), 0x137)
    await p.wr(SCRATCH, 0xCAFE)
    await p.wr(CMP_LO, 0x5555)
    await j.wr(j.DMCONTROL, 3)
    await b.cycles(20)
    n0 = int(dut.n_insn.value)
    await b.cycles(50)
    assert int(dut.n_insn.value) == n0, "held in reset"
    await p.again()
    await j.wr(j.DMCONTROL, 1)
    await b.flag(0x1001FFF8, 5000, 0)
    assert await p.rd(PIN_OUT(0)) == 0x137 and await p.rd(SCRATCH) == 0xCAFE and await p.rd(CMP_LO) == 0x5555
    assert await p.rd(RESTART) >> 8 & 3 == 2, "says who restarted it"
    # program over the probe, started from the debug module: registers, then go
    image, sym = asm("small", f".globl _start\n.section .text\n_start: li a0, {a}\nli a1, 0x600D600D\nsw a1, 0(a0)\n1: j 1b\n", RAM + 0x1C000)
    await j.halt()
    await j.mem_write(RAM + 0x1C000, [int.from_bytes(image[i:i + 4].ljust(4, b"\0"), "little") for i in range(0, len(image), 4)])
    await j.reg(0x7B1, sym["_start"])
    await j.resume()
    await b.flag(a, 2000, 0x600D600D)
    # a push or pop is one step too, although the circuit does it in parts
    image, sym = asm("steps", f""".globl _start
.section .text
_start: cm.push {{ra, s0-s3}}, -48
p1: cm.pop {{ra, s0-s3}}, 48
p2: cm.mva01s s0, s1
p3: mul a2, a0, a1
p4: divu a3, a2, a1
p5: j _start
""", RAM + 0x1C000)
    await j.halt()
    await j.mem_write(RAM + 0x1C000, [int.from_bytes(image[i:i + 4].ljust(4, b"\0"), "little") for i in range(0, len(image), 4)])
    regs = {1: 0x11, 8: 0x80, 9: 7, 18: 0x12, 19: 0x13, 2: RAM + 0x1E000}
    for k, v in regs.items(): await j.reg(0x1000 + k, v)
    await j.reg(0x7B1, sym["_start"])
    await j.reg(0x7B0, dcsr | 4)
    for lap in range(2):
        for at, sp in (("p1", RAM + 0x1E000 - 48), ("p2", RAM + 0x1E000), ("p3", RAM + 0x1E000), ("p4", RAM + 0x1E000), ("p5", RAM + 0x1E000), ("_start", RAM + 0x1E000)):
            await j.wr(j.DMCONTROL, 0x40000001)
            await j.wr(j.DMCONTROL, 1)
            for _ in range(50):
                if await j.rd(j.DMSTATUS) >> 9 & 1: break
            pc, s2 = await j.reg(0x7B1), await j.reg(0x1002)
            assert pc == sym[at] and s2 == sp, f"one step to {at}: at {pc:08x}, expected {sym[at]:08x}, stack {s2:08x}"
        assert b.words(RAM + 0x1E000 - 20, 5) == [0x11, 0x80, 7, 0x12, 0x13], b.words(RAM + 0x1E000 - 20, 5)
        assert await j.reg(0x100D) == 0x80
    dut._log.info(f"NUMBER debugger: code {code:08x}, {j.shifts} shifts")
    b.check()


@cocotb.test()
async def register_bus(dut):
    """Held until ready with stable contents, strobes, random answers; silence ends with a fault after the limit, a late answer harms nobody, restart in the middle of an access."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    lim = int(dut.p_reg.value)
    m, cycles = {}, []
    for lat in (0, 1, 7, 60):
        dut.rb_lat.value = lat
        cmds, want = [], []
        n0 = int(dut.rb_n.value)
        for _ in range(60):
            a = b.r.choice([b.r.randrange(40), b.r.randrange(1 << 24)]) & ~3
            op = b.r.choice(["lw", "lhu", "lbu", "lb", "sw", "sh", "sb", "sw"])
            size = {"w": 4, "h": 2, "b": 1}[op[1]]
            at = b.r.randrange(0, 4, size)
            v = b.r.getrandbits(32)
            cmds.append((op, BUS + a + at, v))
            if op[0] == "s":
                k = ((1 << 8 * size) - 1) << 8 * at
                m[a] = m.get(a, 0) & ~k | v << 8 * at & k
                want.append((a, (1 << size) - 1 << at, 1, None))
            else:
                x = m.get(a, 0) >> 8 * at & (1 << 8 * size) - 1
                if op == "lb" and x >> 7: x |= 0xFFFFFF00
                want.append((a, None, 0, x))
        r = await p.run(cmds)
        for (v, e, c), (a, s, w, x), k in zip(r, want, range(len(want))):
            assert e == 0 and (w or v == x), (cmds[k], hex(v), e, hex(x or 0))
            g = int(dut.rb_log[(n0 + k) % 1024].value)
            assert g >> 40 == a and g >> 35 & 1 == w and (not w or g >> 36 & 15 == s), (hex(g), hex(a), s, w)
        cycles.append((lat, min(c for _, _, c in r)))
        assert int(dut.rb_n.value) - n0 == 60
    dut._log.info(f"NUMBER register bus: load or store of the program with an answer after 0, 1, 7, 60 cycles at most: shortest {cycles} cycles, of them 4 are the measurement")
    # nobody answers
    dut.rb_lat.value = 0
    dut.rb_dead.value = 1
    v, e, c = await p.do("lw", BUS + 0x40)
    assert e == 5 and lim - 5 < c < lim + 60, (e, c)
    assert int(dut.reg_valid.value) == 1, "the request stays until its ready"
    for op in ("sw", "lw", "sb"):
        v, e, c = await p.do(op, BUS + 0x44, 5)
        assert e == (5 if op == "lw" else 7) and c < 40, (op, e, c)
    await p.rd(SYS)
    n0 = int(dut.rb_n.value)
    dut.rb_dead.value = 0
    await b.cycles(80)                                                      # the bus still has up to 60 cycles of patience from the last round
    assert int(dut.rb_n.value) == n0 + 1 and int(dut.reg_valid.value) == 0
    await p.wr(BUS + 0x44, 0xABCD)
    assert await p.rd(BUS + 0x44) == 0xABCD
    # the answer comes in the very cycles around the limit
    for d in range(-4, 5):
        dut.rb_dead.value = 1
        t = cocotb.start_soon(p.do("lw", BUS + 0x44))
        await b.until(lambda: int(dut.reg_valid.value) == 1, 300, 1)
        await b.cycles(lim + d)
        dut.rb_dead.value = 0
        v, e, c = await t
        assert (e == 0 and v == 0xABCD) or e == 5, (d, e, hex(v))
        await b.cycles(20)
        assert await p.rd(BUS + 0x44) == 0xABCD, d
    # the processor alone is started again in the middle of an access (by itself: through the debugger's reset)
    await b.j.reset()
    await b.j.on()
    held = None
    for k in range(16):
        dut.rb_dead.value = 1
        op = "sw" if k < 2 or b.r.random() < 0.5 else "lw"
        if op == "sw": held = 0xFFFFFFFF ^ k                                 # nearly all ones: it would spoil whatever it falls into
        t = cocotb.start_soon(p.do(op, BUS + 0x80, 0xFFFFFFFF ^ k, limit=10 ** 9))
        await b.until(lambda: int(dut.reg_valid.value) == 1, 300, 1)
        await b.j.wr(b.j.DMCONTROL, 3)
        t.cancel()
        assert int(dut.reg_valid.value) == 1, "a request may not be taken back"
        await b.cycles(b.r.choice([5, lim + 50]))
        await p.again()
        if k & 1:                                                           # the answer comes when the new program runs already: it is not for it
            dut.rb_lat.value = 0
            go = cocotb.start_soon(b.j.wr(b.j.DMCONTROL, 1))
            await b.until(lambda: int(dut.dut_rst.value) == 1, 20000, 1)
            await b.cycles(b.r.randrange(16))                               # in its first instructions: later it waits for its own first access and hears nothing else
            dut.rb_dead.value = 0
            await go
        else:
            dut.rb_dead.value = 0
            await b.j.wr(b.j.DMCONTROL, 1)
        await b.flag(0x1001FFF8, 5000, 0)
        assert await p.rd(BUS + 0x80) == held
        assert await p.rd(SYS) == await p.rd(SYS) and not p.irqs()
        assert (await p.do("lw", BUS + 0x1000000))[1] == 5, "the new program does not catch an error any more: its first instructions were disturbed"
    b.check()


@cocotb.test()
async def restart(dut):
    """The program starts the processor again by itself; everything around keeps its state."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    for k in range(4):
        await p.wr(SCRATCH, 0x1000 + k)
        await p.wr(PIN_OUT(1), 0x7)
        await p.do("sw", RESTART, 0)
        await p.do("sw", RESTART, 2)
        assert await p.rd(SCRATCH) == 0x1000 + k, "only the value 1 restarts"
        t = cocotb.start_soon(p.do("sw", RESTART, 1, limit=10 ** 9))
        await b.until(lambda: int(dut.dut_rst.value) == 0, 1000, 1)
        t.cancel()
        await p.again()
        await b.flag(0x1001FFF8, 5000, 0)
        assert await p.rd(SCRATCH) == 0x1000 + k and await p.rd(PIN_OUT(1)) == 7
        assert await p.rd(RESTART) >> 8 & 3 == 1
        await p.wr(RESTART, 0x100)
        assert await p.rd(RESTART) >> 8 & 3 == 0
    b.check()


@cocotb.test()
async def reset_any_time(dut):
    """The reset falls at random times while everything is busy, and rises at random times; afterwards the block works like after the first one, with nothing left behind."""
    b = Bench(dut)
    p = Puppet(b)
    for k in range(25):
        dut.rb_lat.value = b.r.choice([0, 5, 50])
        dut.rb_dead.value = int(k % 5 == 4)
        await p.start()
        assert int(dut.reg_valid.value) == 0 and int(dut.hang.value) == 0
        assert await p.rd(SCRATCH) == 0 and await p.rd(PIN_OUT(0)) == 0 and (await p.rd(RESTART)) == 0
        assert int(dut.st_resetsb_n.value) == 0
        await p.run([("sw", SCRATCH, 5), ("sw", PIN_OUT(0), 0x737), ("sw", WD_LIMIT, 900), ("sw", U_DATA, 0x55), ("sw", CMP_HI, 0), ("mie", 0, ALL_IRQ), ("ie", 0, 8), ("sw", U_IRQ, 3)])
        cmds = [b.r.choice([("sw", BUS + 4 * i, i), ("lw", BUS + 4 * i, 0), ("sw", U_DATA, i), ("lw", RAM + 0x18000, 0), ("sb", RAM + 0x18001, i), ("lw", 0x21000000, 0)]) for i in range(60)]
        t = cocotb.start_soon(p.run(cmds, 10 ** 9))
        dut.irq_p.value = 3000
        await b.cycles(b.r.randrange(5, 1200))
        t.cancel()
        dut.irq_p.value = 0
    dut.rb_dead.value = 0
    await p.start()
    r = await p.run([("sw", RAM + 0x18000, 1), ("lw", RAM + 0x18000, 0), ("sw", BUS, 3), ("lw", BUS, 0)])
    assert r[1][0] == 1 and r[3][0] == 3
    e = b.errors()
    e["reg"] = e["hold"] = 0                                                            # a reset may take a request back
    assert not any(e.values()), e


@cocotb.test()
async def probe_and_reset(dut):
    """The reset of the chip, or the one of the probe, falls in the middle of a transfer of the debugger: the next session works, and the program does not notice the probe's reset."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    j = b.j
    a = RAM + 0x18000

    async def traffic():
        while True:
            w = [b.r.getrandbits(32) for _ in range(3)]
            await j.mem_write(a + 0x100, w)
            await j.mem_read(a + 0x100, 3)

    for k in range(12):
        await j.reset(trst=bool(b.r.randrange(2)))
        await j.on()
        t = cocotb.start_soon(traffic())
        await Timer(b.r.randrange(100, 20000), "ns")
        chip = bool(k % 2)
        t.cancel()
        if chip:
            await p.start()
        else:
            dut.trst_n.value = 0
            await Timer(b.r.randrange(3, 50), "ns")
            dut.trst_n.value = 1
        while int(dut.j_go.value) != int(dut.j_done.value): await b.cycles(5)
        await j.reset(trst=not chip or bool(b.r.randrange(2)))
        await b.cycles(b.r.randrange(200))
        await j.dtmcs(1 << 17 | 1 << 16)                                               # clears an old error of the debug bus
        await j.on()
        v = b.r.getrandbits(32)
        assert await j.mem_write(a, [v]) == 0 and b.word(a) == v, f"round {k}, reset of the {'chip' if chip else 'probe'}"
        assert (await j.mem_read(a))[0][0] == v
        assert await p.rd(a) == v
    b.check()
