"""Function of the die level: power-up, resets, registers over the sideband, READY, CATTRIP, interrupt (tb_die.sv, run.py func)."""
import cocotb
from cocotb.triggers import FallingEdge, Timer

from host import (AON, BUCC, BUCR, BUCSTS, CAUSE, DIE, FATAL, IN_RESET, ISTAT, KEPT, LCLK, LINK, REG_CAP, REG_IRQ, REG_KEEP, REG_PLAY, RESET_KEY, RUNS, SC_CA,
                  SC_OK, SC_TIME, SC_UR, SLOW, ST_ACTIVE, ST_ERROR, STOPPED, STS, TMON, VOLT_OK, VPR, Die, Interrupted, packet, unpack)


@cocotb.test()
async def test_power_up(dut):
    """7.4: every wait of the power-up, in order, and what must not happen before it is over."""
    die = Die(dut)
    await die.start()
    die.put("c_boot", round(3000 / SLOW))           # ten times as long after the supplies were off
    dark = lambda: die.one("phy_mb_rst_n") == 0 and not die.one("ready") and not die.one("cattrip")
    # always-on supply, RESETSB_n still low: nothing lives
    dut.por_n.value = 1
    await die.stays(lambda: dark() and not die.one("phy_sb_rst_n"), 2000, "alive although RESETSB_n is low")
    # RESETSB_n goes up: the sideband works, the main bands stay in reset; the NPU ends wait with their training
    dut.h_sb_rst_n.value = 1
    for c in die.all:
        await die.host_up(c)
    dut.resetsb_n.value = 1
    await die.until(lambda: die.one("phy_sb_rst_n"), 3000, "sideband out of reset")
    # software finds the list of voltages before any of them is there
    v = await die.aon(VPR)
    assert v == 0x0204_0005, hex(v)
    first, last = await die.aon(0x204), await die.aon(0x208)
    assert (last - first) // 4 + 1 == v & 0xFFFF
    for c in die.all:
        assert await die.aon(STS, c) == 0x1, "no channel is connected yet"
    assert await die.aon(IN_RESET) == (1 << die.n) - 1
    await die.stays(dark, 1000, "alive before the voltages are there")
    # voltages there and told, RESETBD_n was high all the time: still nothing (figure 31)
    await die.volts_up()
    assert await die.aon(VOLT_OK) == 1
    await die.stays(dark, 5000, "started without RESETBD_n")
    # RESETBD_n low: held; high: the channels start
    dut.resetbd_n.value = 0
    await die.stays(dark, 1200, "started while RESETBD_n is low")
    dut.resetbd_n.value = 1
    await die.until(lambda: die.one("phy_mb_rst_n") == (1 << die.n) - 1, 10_000, "the main bands start")
    for c in die.all:
        await die.link_up(c)
    # the links are up long before the flash runs
    await die.stays(lambda: not die.one("ready") and not die.one("cattrip"), 5000, "READY too early")
    assert await die.aon(RUNS) == 0
    await die.until(lambda: die.one("s_run") == (1 << die.n) - 1, 60_000, "all channels run", 20)
    assert die.one("s_was_cold") == (1 << die.n) - 1, "the first start has to be a cold one"
    await die.until(lambda: die.one("ready"), 200, "READY after the last channel", 10)
    assert await die.aon(RUNS) == (1 << die.n) - 1
    assert (await die.aon(DIE)) & 0x7F == 0x11
    assert await die.aon(KEPT) == (1 << die.n) - 1
    for c in die.all:
        assert await die.aon(STS, c) == 0x61
        assert await die.aon(CAUSE, c) in (0, 1)
        await die.enable(c)
    # commands
    dut.tr_wr_pm.value = 300
    for c in die.all:
        await die.works(c, 100)
    for c in die.all:
        await die.drain(c)
    die.quiet_check()


@cocotb.test()
async def test_steps_left_out(dut):
    """Steps of the power-up that are missing or too short: nothing may start."""
    die = Die(dut)
    await die.start()
    await die.pins_up()
    dark = lambda: die.one("phy_mb_rst_n") == 0 and not die.one("ready")
    # RESETBD_n before the voltages: does not count
    await die.pulse_bd(1000)
    await die.stays(dark, 2000, "started without voltages")
    # the host says that they are there, the detector on the die says no
    assert (await die.wr(0, VOLT_OK, 1))[0] == SC_OK
    await die.pulse_bd(1000)
    await die.stays(dark, 2000, "started although the supplies are missing")
    assert await die.aon(DIE) & 0x30 == 0x20, "voltages good, or not held"
    dut.vdd_ok.value = 1
    await die.stays(dark, 2000, "started without RESETBD_n after the voltages")
    # Pulses that are shorter than 100 ns are filtered out (tRSTF). The synchronisers of this simulation may make one a cycle longer, and the filter is
    # 105 ns long with 200 MHz.
    spike = 98 if LCLK == 1000 else 94
    for _ in range(5):
        await die.pulse_bd(die.rng.randint(1, spike))
        await Timer(die.rng.randint(150, 400), "ns")
    await die.stays(dark, 2000, "started by a spike on RESETBD_n")
    for _ in range(5):
        dut.resetsb_n.value = 0
        await Timer(die.rng.randint(1, spike), "ns")
        dut.resetsb_n.value = 1
        await Timer(die.rng.randint(150, 400), "ns")
        assert die.one("phy_sb_rst_n"), "a spike on RESETSB_n resets the sideband"
    assert await die.aon(VOLT_OK) == 1, "a spike on RESETSB_n clears registers"
    # the shortest pulse that the host may use, 1 us
    await die.pulse_bd(1000)
    await die.until(lambda: die.one("phy_mb_rst_n") == (1 << die.n) - 1, 10_000, "start after the pulse")
    # in operation: spikes do nothing, a pulse of 1 us takes everything down
    for c in die.all:
        await die.host_up(c)
    await die.until(lambda: die.one("ready"), 60_000, "READY")
    starts = [die.get("s_starts", c) for c in die.all]
    await die.pulse_bd(spike)
    await die.stays(lambda: die.one("ready"), 1000, "READY falls after a spike on RESETBD_n")
    dut.resetbd_n.value = 0
    await die.until(lambda: not die.one("ready") and die.one("phy_mb_rst_n") == 0, 1000, "RESETBD_n takes effect")
    assert die.one("phy_sb_rst_n") and await die.aon(VOLT_OK) == 1
    dut.resetbd_n.value = 1
    await die.until(lambda: die.one("ready"), 60_000, "READY again")
    assert [die.get("s_starts", c) for c in die.all] == [n + 1 for n in starts]
    assert die.one("s_was_cold") == 0, "RESETBD_n does not touch the RAMs"
    assert await die.aon(CAUSE) == 1
    die.quiet_check()


@cocotb.test()
async def test_always_on_registers(dut):
    """5.9.1: every offset of every channel, over the sideband with 32 and 64 bits and over the main band."""
    die = Die(dut)
    await die.power_up()
    ones = (1 << die.n) - 1
    model = [{a: v for a, (v, _) in AON.items()} for _ in die.all]
    for m in model:
        m.update({0x244: 0x11 | die.n << 16, 0x248: ones, 0x254: ones})
    offsets = [a for a in range(0, 0x400, 4) if not 0x300 <= a < 0x320]

    async def compare(c, a):
        way = die.rng.randrange(3)
        want = model[c].get(a, 0)
        if way == 0:
            got = await die.aon(a, c)
        elif way == 1:
            sc, got = await die.rd(c, a & ~7, wide=1)
            assert sc == SC_OK
            got = got >> (8 * (a & 4)) & 0xFFFFFFFF
        else:
            st, got = await die.main_reg(c, 0, a, mmio=0)
            assert st == 0
        assert got == want, f"channel {c}, register {a:#x} by way {way}: {got:#x} instead of {want:#x}"

    async def one_channel(c):
        rng = die.rng
        for a in rng.sample(offsets, len(offsets)) if c == 0 else list(AON) + rng.sample(offsets, 40):
            await compare(c, a)
        for _ in range(60):                     # writes: only what can be written changes, and only in this channel
            a = rng.choice(list(AON) + offsets)
            v = rng.getrandbits(32) | (a & ~7 == VOLT_OK)       # a write of 64 bits to the register beside it reaches it, too
            way = rng.randrange(3)
            half = [(a, v)]
            if way == 0:
                assert (await die.wr(c, a, v))[0] == SC_OK
            elif way == 1:
                hi = rng.getrandbits(32)
                half = [(a & ~7, v), (a | 4, hi)]
                assert (await die.wr(c, a & ~7, v | hi << 32, wide=1))[0] == SC_OK
            else:
                assert (await die.main_reg(c, 1, a, v, mmio=0))[0] == 0
            for x, y in half:
                if AON.get(x, (0, 0))[1]:
                    model[c][x] = y & AON[x][1]
        for a in AON:
            await compare(c, a)

    tasks = [cocotb.start_soon(one_channel(c)) for c in die.all]
    for t in tasks:
        await t
    # state of the link, 0x300..: Active, no error, everything connected; flits are counted
    for c in die.all:
        v = await die.aon(LINK, c)
        assert v & 0xF == ST_ACTIVE and v >> 4 & 7 == 0 and v >> 8 & 7 == 1 and v >> 12 & 7 == 7, hex(v)
        assert await die.aon(LINK + 0x18, c) > 50 and await die.aon(LINK + 0x1C, c) > 50
        assert (await die.main_reg(c, 0, LINK, mmio=0))[1] == v
    die.quiet_check()


@cocotb.test()
async def test_maddr(dut):
    """5.9.1.4: MADDR moves the MMIO registers of a channel, for the sideband only (errata D12)."""
    die = Die(dut)
    await die.power_up()
    for c in die.all:
        assert (await die.wr(c, 0x010, 0x1000 * (c + 5) | 0xABC))[0] == SC_OK
        assert await die.aon(0x010, c) == 0x1000 * (c + 5)
    for c in die.all:
        base = 0x1000 * (c + 5)
        assert await die.wr(c, base + REG_PLAY, 0xCAFE0000 + c, mmio=1) == (SC_OK, 0)
        assert await die.rd(c, base + REG_PLAY, mmio=1) == (SC_OK, 0xCAFE0000 + c)
        for wrong in (0, base + 0x1000, base ^ 0x80000):
            assert (await die.rd(c, wrong + REG_PLAY, mmio=1))[0] == SC_UR
        assert await die.main_reg(c, 0, REG_PLAY) == (0, 0xCAFE0000 + c), "the main band uses the plain offset"
    # written over the main band it works in the same way
    assert (await die.main_reg(0, 1, 0x010, 0, mmio=0))[0] == 0
    assert await die.aon(0x010) == 0
    assert await die.rd(0, REG_PLAY, mmio=1) == (SC_OK, 0xCAFE0000)
    # it outlives a reset of the channel (BUCR 10 over the main band, with the plain offset)
    await die.bucr(1, 2, main=True)
    assert await die.aon(0x010, 1) == 0x6000
    die.quiet_check()


@cocotb.test()
async def test_sideband_packets(dut):
    """5.8, table 14: any packets, also wrong ones, back to back; every sound request has exactly one right answer. In the second half also
    packets with one wrong bit anywhere. If it is in the header, nothing tells for sure where the next packet begins: what looks like a request in the data
    of such a packet is none, and the read that follows may stay without an answer, but nothing behind it."""
    die = Die(dut)
    await die.power_up()
    rng, c = die.rng, 0
    for i in die.all:
        assert (await die.wr(i, 0x010, 0))[0] == SC_OK
    mmio = {REG_CAP: 0x01020304, REG_PLAY: 0, REG_KEEP: (await die.rd(c, REG_KEEP, mmio=1))[1], ISTAT: 0x7FFF, TMON: 0, BUCC: 1, BUCSTS: 1, REG_IRQ: 0}
    writable = {REG_PLAY, REG_KEEP}
    aon = {0x010: 0, 0x018: 0}
    fixed = {a: v for a, (v, w) in AON.items() if v is not None and not w}
    fixed[VOLT_OK] = 1

    def access(cfg, wr, a, be, w):
        """One word; returns status and data."""
        mask = sum(0xFF << 8 * i for i in range(4) if be >> i & 1)
        if cfg:
            if a >= 0x400:
                return SC_UR, 0
            if wr and a in aon and mask:
                aon[a] = (aon[a] & ~mask | w & mask) & AON[a][1]
            return SC_OK, 0 if wr else aon.get(a, fixed.get(a, 0))
        if a >> 12 != aon[0x010] >> 12 & 0xFF or a & 0xFFF >= 0x400:
            return SC_UR, 0
        a &= 0xFFF
        if wr and a in writable:
            mmio[a] = mmio[a] & ~mask | w & mask
        if wr and a == ISTAT:
            mmio[a] &= ~(w & mask)
        return SC_OK, 0 if wr else mmio.get(a, 0)

    sent, want = 0, []
    first = die.get("log_n", c)
    bad = hurt = swept = 0                          # packets with wrong data, with a wrong header; the tag behind the last of these

    async def answers(limit):
        """Takes answers until at most `limit` are missing."""
        nonlocal first
        while True:
            while want and die.get("log_n", c) > first:
                await answer(die, c, first, want)
                first += 1
            if sum(not maybe for *_, maybe in want) <= limit:
                return
            await die.until(lambda: die.get("log_n", c) > first, 50_000, f"answer; {len(want)} are missing")
    places = [REG_CAP, REG_PLAY, REG_KEEP, ISTAT, TMON, 0x010, 0x018, 0x200, 0x204, 0x210, 0x3F8, 0x058]
    for n in range(500):
        if n == 200:                                # so far every packet with wrong data is one event
            await answers(0)
            await Timer(5, "us")
            assert die.get("log_n", c) == first, "answers that nobody has asked for"
            assert die.event(c, 9) == bad, "events for damaged packets"
        kind = rng.choice(["ok"] * 12 + ["parity", "poison", "space", "align", "far", "op", "cpl", "vendor"] + ["damaged"] * 3 * (n >= 200))
        op = rng.choice([0b00000, 0b00001, 0b00100, 0b00101, 0b01000, 0b01001, 0b01100, 0b01101])
        wide, cfg, wr = op >> 3 & 1, op >> 2 & 1, op & 1
        a = rng.choice(places) & ~(7 if wide else 3)
        a -= 0x100 if cfg and a >> 5 == 0x300 >> 5 else 0       # there the counters of the link go on
        be = rng.choice([None, None, rng.getrandbits(8 if wide else 4)])
        d = rng.getrandbits(64 if wide else 32) if wr else 0
        if cfg and wr and a == 0x010 and rng.random() < 0.5:
            d &= ~0xFF000                           # MADDR moves the MMIO registers
        if not cfg and rng.random() < 0.8:
            a += aon[0x010] & 0xFF000
        tag, more = (swept + rng.randrange(1, 32)) % 32, {}
        if a & 0xFFF & ~7 == BUCC & ~7 and wr:
            continue                                # EN stays on
        if kind == "damaged" and rng.random() < 0.5:    # its data look like a request that would do harm
            wide = wr = 1
            op, a, be = 0b01001 | cfg << 2, 0x018 if cfg else REG_PLAY, None
            x, to = rng.choice([(1, BUCR), (1, REG_KEEP), (5, 0x018), (5, VOLT_OK), (9, REG_PLAY), (0, REG_PLAY), (4, 0x200)])
            d = packet(x, to + (0 if x & 4 else aon[0x010] & 0xFF000), tag=rng.randrange(32)) % (1 << 64)
        if kind == "parity":
            more = {"bad_d": 1}
        elif kind == "poison":
            more = {"ep": 1}
        elif kind == "space":
            more = {"space": rng.randrange(15)}
        elif kind == "align":
            a |= rng.randint(1, 3) if not wide else rng.choice([1, 2, 3, 4, 6])
        elif kind == "far":                             # past the window of MADDR; if it was past it already, perhaps into it
            a ^= 1 << rng.randint(12, 19)
        elif kind == "op":
            op = rng.choice([0b00010, 0b00011, 0b01010, 0b01011])      # requests that UCIe has and HBF does not use
        elif kind == "cpl":
            op, d = rng.choice([(0b10000, 0), (0b10001, d & 0xFFFFFFFF), (0b11001, d)])
        elif kind == "vendor":
            op, a, d = 0b10010, 0x48 | rng.getrandbits(1) << 8, 0
        if op in (0b00010, 0b01010, 0b00011, 0b01011):
            wr, d = op & 1, d if op & 1 else 0
        p = packet(op, a, d, tag, be, **more)
        if kind == "damaged":
            words = 4 if d or wr or op == 0b11001 else 2
            i = rng.choice([rng.randrange(5), rng.randrange(63), rng.randrange(32 * words)])
            await die.inject(c, p ^ 1 << i, words)
            if i >= 63:
                bad += 1
                continue
            hurt, swept = hurt + 1, tag             # a packet without data brings everything in order again
            p = packet(0b00100, 0, 0, tag)
            await die.inject(c, p)
            want.append((0b10001, tag, SC_OK, fixed[0], p, True))
            continue
        await die.inject(c, p)
        if kind == "parity":
            bad += 1
            continue
        if kind in ("cpl", "vendor"):
            continue
        be = (0xFF if op & 8 else 0x0F) if be is None else be
        sc, value = SC_UR, 0
        if kind in ("ok", "far"):
            sc, value = access(cfg, wr, a, be & 15, d & 0xFFFFFFFF)
            if wide and sc == SC_OK:
                sc, high = access(cfg, wr, a + 4, be >> 4, d >> 32)
                value |= high << 32
        if sc != SC_OK:
            want.append((0b11001, tag, sc, p & (1 << 64) - 1, p, False))
        else:
            want.append((0b10000 if wr else 0b11001 if wide else 0b10001, tag, sc, value, p, False))
        sent += 1
        if rng.random() < 0.3:
            await Timer(rng.randint(100, 2000), "ns")
        await answers(40)
    await answers(0)
    await Timer(20, "us")
    await answers(0)
    assert die.get("log_n", c) == first, "answers that nobody has asked for"
    assert 0.9 * bad <= die.event(c, 9) <= bad + 3 * hurt, "events for damaged packets"           # some come in the same cycles
    assert die.get("s_starts", c) == 1 and die.get("phy_mb_rst_n", c) and await die.aon(VOLT_OK, 1) == 1, "reset by nobody"
    assert await die.aon(0x018, c) == aon[0x018]
    dut._log.info(f"{sent} requests answered, {bad} with wrong data and {hurt} with a wrong header dropped, {die.event(c, 9)} events")
    for a in sorted(writable):
        assert await die.rd(c, (aon[0x010] & 0xFF000) + a, mmio=1) == (SC_OK, mmio[a]), "written by nobody"
    # nothing of this has reached another channel, and the main band still works
    assert await die.rd(1, REG_PLAY, mmio=1) == (SC_OK, 0)
    await die.works(c)
    await die.drain(c)
    die.quiet_check()


async def answer(die, c, i, want):
    """Packet i has to be the first answer in the list; those that may be missing are left out if it is another one."""
    assert want, "an answer that nobody has asked for"
    got = unpack(await die.seen(c, i))
    assert got["zero"] == 0 and got["dst"] == 5 and got["src"] == 1 and got["cr"] == 1, got
    while True:
        op, tag, sc, value, asked, maybe = want.pop(0)
        if not maybe or not want or (got["op"], got["tag"], got["addr"], got["data"]) == (op, tag, sc, value):
            break
    assert (got["op"], got["tag"], got["addr"], got["data"]) == (op, tag, sc, value), (
        f"request {asked & 31:05b} to {asked >> 32 & 0xFFFFFF:#x}: {got['op']:05b} {got['tag']} {got['addr']} {got['data']:#x} "
        f"instead of {op:05b} {tag} {sc} {value:#x}")


@cocotb.test()
async def test_sideband_order(dut):
    """The worst that a wrong bit in an opcode can do: the base die takes the next packets apart in the wrong place, and what follows
    are writes of small numbers, which look like headers with data. The NPU end puts it in order: one access without an answer, and
    the next one works."""
    die = Die(dut)
    await die.power_up()
    c, die.tries = 1, 2
    for value in (1, 3, 9, 0x19):
        await die.inject(c, packet(1, REG_KEEP, value) ^ 1, 4)          # a read now, and its data are the next packet
        late = die.late
        assert (await die.wr(c, REG_PLAY, value, mmio=1))[0] == SC_OK, "the second try does not work either"
        assert die.late == late + 1, "it was in order: this is not what we want to test"
        assert await die.rd(c, REG_PLAY, mmio=1) == (SC_OK, value) and die.late == late + 1
        assert (await die.rd(c, REG_KEEP, mmio=1))[1] != value or value == 9
    die.quiet_check()


@cocotb.test()
async def test_sideband_errors(dut):
    """One packet in twelve has a wrong bit, in both directions, of the registers and of the adapters, and from the first one on. An access without an answer is
    made once more. Everything comes up, nobody reads a wrong value, and nothing is written or reset that nobody has asked for. Every
    channel is told of damaged packets, the one that was reset again after it."""
    die = Die(dut)
    await die.start()
    dut.cfg_sb_err.value = (1 << 32) // 12
    die.tries, rng = 10, die.rng
    await die.pins_up()
    await die.volts_up()
    await die.pulse_bd()
    for c in die.all:
        await die.host_up(c)
    for c in die.all:
        await die.link_up(c, 200_000)
    await die.until(lambda: die.one("ready"), 60_000, "READY")
    have, starts = {}, [1] * die.n
    for c in die.all:
        await die.enable(c)
        for a, mmio in ((REG_PLAY, 1), (REG_KEEP, 1), (0x018, 0)):
            assert (await die.wr(c, a, 0, mmio))[0] == SC_OK
            have[c, a, mmio] = 0
    for n in range(20 * die.n):
        c, a, mmio = rng.choice(list(have))
        if rng.random() < 0.5:
            have[c, a, mmio] = rng.choice([rng.getrandbits(32), rng.randrange(4), packet(rng.choice([0, 1, 4, 5]), a) & 0xFFFFFFFF])
            assert (await die.wr(c, a, have[c, a, mmio], mmio))[0] == SC_OK
        else:
            assert await die.rd(c, a, mmio) == (SC_OK, have[c, a, mmio])
    c = rng.choice(die.all)
    late = die.late
    await die.bucr(c, 2, recover=False)
    starts[c] += 1                                      # once more for each answer that has got lost, if the reset was over by then
    await Timer(3, "us")
    await die.host_down(c)
    await die.host_up(c)
    await die.link_up(c, 200_000)
    await die.until(lambda: die.get("s_run", c), 100_000, "the channel runs again")
    late = die.late - late
    # When a packet TO a channel is damaged is chance, and the reset has cleared the events of channel c; that one is counted is no
    # chance. One packet in twelve: 300 reads without any have a probability of 5e-12. Event 9 counts damaged register accesses only:
    # a message between the two adapters with damaged data is dropped and counted by the adapter itself (link state word 5).
    for i in die.all:
        for _ in range(300):
            if die.event(i, 9):
                break
            assert await die.rd(i, REG_KEEP, mmio=1) == (SC_OK, have[i, REG_KEEP, 1])
        assert die.event(i, 9), f"channel {i} was told of no damaged packet"
    bad = [die.event(i, 9) for i in die.all]
    dut.cfg_sb_err.value = 0
    await Timer(20, "us")
    for (i, a, mmio), v in have.items():
        assert await die.rd(i, a, mmio) == (SC_OK, 0 if (i, a) == (c, REG_PLAY) else v), f"register {a:#x} of channel {i}"
    for i in die.all:
        assert starts[i] <= die.get("s_starts", i) <= starts[i] + late * (i == c), f"resets of channel {i}"
    assert await die.aon(VOLT_OK) == 1 and die.one("ready")
    assert die.late > 0, "no access was left without an answer"
    dut._log.info(f"{die.late} accesses made once more, {bad} damaged packets seen by the channels")
    die.quiet_check()


@cocotb.test()
async def test_bucr(dut):
    """5.9.2.5: every type, over the main band and over the sideband, while the other channels work on without noticing."""
    die = Die(dut)
    await die.power_up()
    dut.tr_wr_pm.value = 250
    rng = die.rng
    for main in (True, False):
        for kind in (0, 1, 2):
            c = rng.randrange(die.n)
            others = [i for i in die.all if i != c]
            for i in others:
                await die.works(i, 1)
            await die.works(c, 30)
            await die.drain(c)                          # the host ends its commands first (7.3)
            play, mark = rng.getrandbits(32), rng.getrandbits(32)
            assert (await die.wr(c, REG_PLAY, play, mmio=1))[0] == SC_OK
            assert (await die.wr(c, REG_KEEP, mark, mmio=1))[0] == SC_OK
            before = {n: [die.get(n, i) for i in die.all] for n in ("s_starts", "n_lost", "n_refused", "h_replays", "s_events")}
            log = {code: die.event(c, code) for code in range(1, 13)}
            done = [die.get("n_rd", i) + die.get("n_wr", i) for i in die.all]
            for i in others:
                die.put("gap_clr", 1, i)
            await Timer(50, "ns")
            die.put("gap_clr", 0)
            t0 = cocotb.utils.get_sim_time("ns")
            await die.bucr(c, kind, main)
            dut._log.info(f"BUCR type {kind:02b} over the {'main band' if main else 'sideband'}: {cocotb.utils.get_sim_time('ns') - t0:.0f} ns")
            assert die.one("ready"), "READY belongs to the whole stack"
            assert await die.aon(CAUSE, c) == 4 + kind
            assert die.get("s_starts", c) == before["s_starts"][c] + (kind == 2), "reset of the flash channel"
            if kind != 2:                               # for the log: 10 or 11 for this BUCR, 1 for the new link, no error
                new = {code: die.event(c, code) - n for code, n in log.items() if die.event(c, code) != n}
                assert new == {1: 1, 10 + kind: 1}, f"link events (code: how often) {new}"
            if kind == 2:
                await die.until(lambda: die.get("s_run", c), 20_000, "the channel runs again")
                assert not die.get("s_was_cold", c)
                await die.enable(c)
            assert (await die.rd(c, REG_PLAY, mmio=1))[1] == (0 if kind == 2 else play)
            assert (await die.rd(c, REG_KEEP, mmio=1))[1] == mark
            assert die.get("n_lost", c) == before["n_lost"][c]
            await die.works(c, 60)
            for i in others:
                for n, v in before.items():
                    assert die.get(n, i) == v[i], f"{n} of channel {i} changed when channel {c} was reset"
                assert die.get("n_rd", i) + die.get("n_wr", i) > done[i] + 50 and die.get("gap_max", i) < 2000
                assert await die.aon(CAUSE, i) in (0, 4, 5, 6)
    for c in die.all:
        await die.drain(c)
    die.quiet_check()


@cocotb.test()
async def test_bucr_with_commands(dut):
    """BUCR while commands are under way, against 7.3: their answers are lost, but never mixed up with new ones."""
    die = Die(dut)
    await die.power_up()
    dut.tr_wr_pm.value = 300
    c = 1
    for kind in (0, 1, 2) * 3:
        await die.works(c, 30)
        assert die.get("n_open", c) > 0
        lost, starts = die.get("n_lost", c), die.get("s_starts", c)
        await die.bucr(c, kind, recover=False)
        if kind == 0:                                   # flits were lost: the link layers have to go, too
            die.put("h_adp_on", 0, c)
            await die.until(lambda: die.get("h_state", c) != ST_ACTIVE, 20_000, "the base die goes down", 20)
            await Timer(die.rng.randint(100, 5000), "ns")
            await die.bucr(c, 1, recover=False)
            await Timer(5, "us")                        # the NPU side is down all the time, so nothing can be seen there
        await die.follow(c, True)
        assert die.get("n_lost", c) > lost
        assert die.get("s_starts", c) == starts + (kind == 2)
        assert await die.aon(CAUSE, c) == (6 if kind == 2 else 5), hex(await die.aon(CAUSE, c))
        if kind == 2:
            await die.until(lambda: die.get("s_run", c), 20_000, "the channel runs again")
            await die.enable(c)
        await die.works(c, 100)
    # programs that take longer than T_DRAIN: the channel goes along
    await die.drain(c)
    dut.c_prog.value, dut.tr_wr_pm.value = 60_000, 1000
    starts = die.get("s_starts", c)
    die.traffic(1, c)
    await die.until(lambda: die.get("n_open", c) > 20, 20_000, "writes under way")
    await die.bucr(c, 1)
    assert await die.aon(CAUSE, c) == 7 and die.get("s_starts", c) == starts + 1
    await die.until(lambda: die.get("s_run", c), 20_000, "the channel runs again")
    dut.c_prog.value, dut.tr_wr_pm.value = 400, 300
    await die.enable(c)
    await die.works(c, 100)
    await die.drain(c)
    die.quiet_check()


@cocotb.test()
async def test_second_bucr(dut):
    """A second BUCR while the first one still waits for its answer to leave: both answers were OKAY, and one reset of the stronger kind serves both. Two
    of them would hit a host that has followed the first one and is already back at work."""
    die = Die(dut)
    await die.power_up()
    dut.ref_half.value = 5000                           # T_ANSWER is 1 us
    for first, second in ((2, 0), (2, 1), (1, 0), (0, 2), (0, 1), (1, 2), (2, 2), (1, 1)):
        c, kind = die.rng.randrange(die.n), max(first, second)
        starts, links = die.get("s_starts", c), die.event(c, 11)
        for k in (first, second):
            assert (await die.main_reg(c, 1, BUCR, RESET_KEY | k))[0] == 0
            await Timer(die.rng.randint(150, 250), "ns")
        assert die.get("phy_mb_rst_n", c), "the first reset has already begun: this is not what we want to test"
        await die.follow(c, True)
        await die.stays(lambda: die.get("h_state", c) == ST_ACTIVE and die.get("phy_mb_rst_n", c), 6000, f"BUCR {first} and {second}: a second reset")
        assert die.get("s_starts", c) == starts + (kind == 2), f"BUCR {first} and {second}: resets of the channel"
        assert await die.aon(CAUSE, c) == 4 + kind
        if kind == 1:
            assert die.event(c, 11) == links + 1, f"BUCR {first} and {second}: resets of the link layer"
        await die.until(lambda: die.get("s_run", c), 20_000, "the channel runs")
        await die.enable(c)
        await die.works(c, 40)
        await die.drain(c)
    die.quiet_check()


@cocotb.test()
async def test_link_error(dut):
    """LinkError of one channel, by the PHY, by a partner that was reset, with or without its PHY: the others work on, BUCR 01 heals it."""
    die = Die(dut)
    await die.power_up()
    dut.tr_wr_pm.value = 300
    for c in die.all:                               # a Retrain costs time and nothing else
        await die.works(c, 20)
        seen, lost = die.event(c, 2), die.get("n_lost", c)
        die.put("do_retrain", 1, c)
        await Timer(5, "ns")
        die.put("do_retrain", 0, c)
        await die.until(lambda: die.event(c, 2) == seen + 1, 2000, "the event for a Retrain", 10)
        await die.works(c, 50)
        assert die.get("n_lost", c) == lost and die.event(c, 1) == 1
    for how in ("phy", "partner", "adapter", "phy", "twice"):
        c = die.rng.randrange(die.n)
        for i in die.all:
            await die.works(i, 20)
        before = {n: [die.get(n, i) for i in die.all] for n in ("s_starts", "n_lost", "h_replays")}
        if how == "partner":                        # the NPU side is reset alone
            await die.host_down(c)
            await Timer(100, "ns")
        elif how == "adapter":                      # its PHY stays, so only the messages of the fresh adapter tell of it
            die.put("h_adp_on", 0, c)
            await Timer(50, "ns")
            for up in (0, 1):
                die.put("h_adp_rst_n", up, c)
                die.put("h_link_rst_n", up, c)
                await Timer(100, "ns")
            die.put("h_adp_on", 1, c)
        else:
            die.put("do_linkerror", 1, c)
            await Timer(5, "ns")
            die.put("do_linkerror", 0, c)
        if how != "partner":                        # adapter: its first messages come before `h_adp_on` and get lost, so after SB_REPEAT
            await die.until(lambda: die.get("h_state", c) == ST_ERROR, 6000 if how == "adapter" else 2000, "the NPU sees LinkError", 10)
        await Timer(2, "us")
        v = await die.aon(LINK, c)                  # the sideband still works
        assert v & 0xF == ST_ERROR and v >> 4 & 7 == (6 if how == "adapter" else 1) and v >> 9 & 1 == 1, hex(v)
        assert die.one("ready") and die.get("s_run", c)
        assert (await die.rd(c, BUCSTS, mmio=1)) == (SC_OK, 1)
        if how == "twice":
            await die.bucr(c, 0, recover=False)     # type 00 does not help here; harmless
            await Timer(20, "us")
        await die.bucr(c, 1, recover=False)
        await Timer(1000 + 100 * die.rng.randrange(60), "ns")
        await die.host_down(c)
        await die.host_up(c)
        await die.link_up(c)
        assert await die.aon(CAUSE, c) == 5
        assert die.get("s_starts", c) == before["s_starts"][c], "the flash channel must not be reset"
        assert die.event(c, 12 if how == "adapter" else 3) >= 1 and die.event(c, 11) >= 1, "no event for the log"
        if how in ("phy", "twice"):
            assert die.get("n_lost", c) > before["n_lost"][c]
        await die.works(c, 100)
        for i in die.all:
            if i != c:
                assert all(die.get(n, i) == v[i] for n, v in before.items()), f"channel {i} was disturbed"
    assert sum(die.event(c, 12) for c in die.all) == 1, "reset of the partner alone"
    for c in die.all:
        await die.drain(c)
    die.quiet_check()


@cocotb.test()
async def test_link_error_early(dut):
    """LinkError at any moment of the way up, also before a link layer has ever seen Active: BUCR 01 heals that, too."""
    die = Die(dut)
    await die.power_up()
    rng = die.rng
    for n in range(24):
        c = n % die.n
        await die.host_down(c)
        await Timer(rng.randint(300, 1500), "ns")
        await die.bucr(c, 1, recover=False)
        await Timer(rng.randint(500, 2500), "ns")
        await die.host_up(c)
        await Timer(rng.randint(1, 700), "ns")
        die.put("do_linkerror", 1, c)                   # does nothing as long as the PHYs have not met
        await Timer(3, "ns")
        die.put("do_linkerror", 0, c)
        await Timer(rng.randint(1, 1500), "ns")
        await die.host_down(c)
        await die.bucr(c, 1, recover=False)
        await Timer(3, "us")                            # it has nothing to wait for
        await die.host_up(c)
        await die.link_up(c)
        if n >= 18:
            await die.works(c, 40)
            await die.drain(c)
    die.quiet_check()


@cocotb.test()
async def test_both_ways(dut):
    """Registers over the sideband and over the main band of the same channel at the same time."""
    die = Die(dut)
    await die.power_up()
    fixed = {a: v for a, (v, w) in AON.items() if v is not None and not w and a not in (0x25C,)}

    async def side(c, rng):
        pwr = 0
        for _ in range(60):
            if rng.random() < 0.3:
                pwr = rng.getrandbits(32)
                assert (await die.wr(c, 0x018, pwr))[0] == SC_OK
            elif rng.random() < 0.3:
                assert await die.aon(0x018, c) == pwr
            elif rng.random() < 0.3:
                v = rng.getrandbits(32)
                assert await die.wr(c, REG_PLAY, v, mmio=1) == (SC_OK, 0)
                assert await die.rd(c, REG_PLAY, mmio=1) == (SC_OK, v)
            else:
                a = rng.choice(list(fixed))
                assert await die.aon(a, c) == fixed[a], hex(a)
            await Timer(rng.randint(1, 200), "ns")

    async def main(c, rng, going):
        maddr = 0
        while going():
            if rng.random() < 0.2:
                maddr = 0                           # it moves the registers for the other way: only 0 here
                assert (await die.main_reg(c, 1, 0x010, maddr, mmio=0))[0] == 0
            elif rng.random() < 0.3:
                v = rng.getrandbits(32)
                assert (await die.main_reg(c, 1, REG_KEEP, v))[0] == 0
                assert await die.main_reg(c, 0, REG_KEEP) == (0, v)
            else:
                a = rng.choice(list(fixed))
                assert await die.main_reg(c, 0, a, mmio=0) == (0, fixed[a]), hex(a)
            await Timer(rng.randint(1, 100), "ns")

    tasks = [cocotb.start_soon(side(c, die.rng)) for c in die.all]
    others = [cocotb.start_soon(main(c, die.rng, lambda: not all(t.done() for t in tasks))) for c in die.all]
    for t in tasks + others:
        await t
    die.quiet_check()


@cocotb.test()
async def test_interrupt(dut):
    """The interrupt reaches the NPU side as a level: at once, after lost messages, without the main link, across resets."""
    die = Die(dut)
    await die.power_up()
    for i in die.all:
        die.traffic(1, i)

    async def follows(c, level, ns, why):
        return await die.until(lambda: die.get("h_irq", c) == level, ns, why, 10)

    for c in die.all:
        for level in (1, 0, 1, 0):
            die.put("c_irq", level, c)
            t = await follows(c, level, 2000, f"interrupt {level} of channel {c}")
            assert all(not die.get("h_irq", i) for i in die.all if i != c), "interrupt at another channel"
        dut._log.info(f"channel {c}: the level arrives after {t} ns")
    c = 0
    # by register, as the real one: rises and falls with accesses under way
    for level in (1, 0):
        assert (await die.wr(c, REG_IRQ, level, mmio=1))[0] == SC_OK
        await follows(c, level, 2000, "interrupt by register")
    # a lost message is made up for by the next repeat
    dut.cfg_drop_irq.value = 1
    die.put("c_irq", 1, c)
    await Timer(round(12 * SLOW), "us")
    assert not die.get("h_irq", c)
    dut.cfg_drop_irq.value = 0
    await follows(c, 1, 9000, "repeat after a lost message")            # IRQ_REPEAT = 8192 cycles
    n = die.get("n_irq", c)
    await Timer(round(33 * SLOW), "us")
    assert 3 <= die.get("n_irq", c) - n <= 5, "repeats"
    # main link gone
    die.put("do_linkerror", 1, c)
    await Timer(5, "ns")
    die.put("do_linkerror", 0, c)
    await Timer(1, "us")
    for level in (0, 1):
        die.put("c_irq", level, c)
        await follows(c, level, 2000, "interrupt without main link")
    # a reset of the channel takes the level away; afterwards it comes back if the reason is still there
    await die.bucr(c, 2, recover=False)
    await follows(c, 0, 20_000, "no interrupt from a channel in reset")
    await follows(c, 1, 20_000, "interrupt after the reset")
    await die.host_down(c)
    await die.host_up(c)
    await die.link_up(c)
    die.put("c_irq", 0, c)
    await follows(c, 0, 2000, "interrupt goes away")
    for i in die.all:
        await die.drain(i)
    die.quiet_check()


@cocotb.test()
async def test_ready(dut):
    """READY: a channel that cannot run or does not answer must not hold up the stack; none at all keeps it low."""
    die = Die(dut)
    full = (1 << die.n) - 1
    # one channel reports a fatal error, one is silent
    await die.start()
    die.put("c_broken", 1, 0)
    await die.pins_up()
    await die.volts_up()
    await die.pulse_bd()
    await die.until(lambda: die.one("ready"), 60_000, "READY with a broken channel")
    assert await die.aon(RUNS) == full & ~1 and await die.aon(FATAL) == 1
    assert await die.aon(STS, 0) == 0x41 and await die.aon(STS, 1) == 0x61
    assert await die.aon(DIE) & 0x7F == 0x11
    # restarted alone by BUCR: this time it works, READY stays all the time
    for c in die.all:
        await die.host_up(c)
        await die.link_up(c)
    die.put("c_broken", 0, 0)
    watch = cocotb.start_soon(die.stays(lambda: die.one("ready"), 20_000, "READY falls when a single channel is reset", 10))
    await die.bucr(0, 2)
    await die.until(lambda: die.get("s_run", 0), 20_000, "channel 0 runs")
    await watch
    await Timer(200, "ns")
    assert await die.aon(RUNS) == full and await die.aon(FATAL) == 0
    # one channel is silent: READY comes late, and says so
    die.put("c_silent", 1, 1)
    await die.pulse_bd()
    assert not die.one("ready")
    await Timer(50, "us")
    assert not die.one("ready") and await die.aon(RUNS) == full & ~2
    await die.until(lambda: die.one("ready"), 250_000, "READY without the silent channel")
    assert await die.aon(DIE) & 0x7F == 0x51 and await die.aon(STS, 1) == 0x41
    # it wakes up later on
    die.put("c_silent", 0, 1)
    await die.until(lambda: die.get("s_run", 1), 20_000, "channel 1 runs")
    await Timer(300, "ns")
    assert await die.aon(RUNS) == full
    # no channel at all: no READY, but the registers tell why
    die.put("c_broken", 1)
    await die.pulse_bd()
    await Timer(30, "us")
    assert await die.aon(FATAL) == full
    await die.stays(lambda: not die.one("ready"), 200_000, "READY without a channel", 1000)
    die.quiet_check()


@cocotb.test()
async def test_ready_without_links(dut):
    """READY and STS.RDY speak for the base die, not for the links (header of hbf_aon): the NPU ends of one and of all channels stay in reset for
    100 us after the start. The link state names the channel whose link is missing, its sideband works, and traffic runs as soon as its other end is there."""
    die = Die(dut)
    full = (1 << die.n) - 1
    await die.start()
    await die.pins_up()
    await die.volts_up()
    for missing in ([die.rng.randrange(die.n)], list(die.all)):
        there = [c for c in die.all if c not in missing]
        await die.pulse_bd()
        for c in there:
            await die.host_up(c)
        t = await die.until(lambda: die.one("ready"), 60_000, f"READY without the links of {missing}")
        dut._log.info(f"links of {missing} missing: READY {t} ns after RESETBD_n")
        for c in there:
            await die.link_up(c)
            await die.enable(c)
            die.traffic(1, c)
        for _ in range(10):
            await Timer(10, "us")
            assert die.one("ready") and await die.aon(DIE) & 0x7F == 0x11 and await die.aon(RUNS) == full
            for c in die.all:
                assert await die.aon(STS, c) == 0x61, "the channel takes commands, whoever brings them"
                assert await die.aon(LINK, c) & 0xF == (0 if c in missing else ST_ACTIVE), f"link state of channel {c}, links of {missing} are missing"
                assert (await die.rd(c, REG_CAP, mmio=1)) == (SC_OK, 0x01020304), "registers of a channel without a link"
                assert sum(die.event(c, k) for k in range(2, 13)) == 0, f"channel {c}: a link that has never been there is no error"
        assert all(die.get("n_rd", c) > 100 and die.get("n_lost", c) == 0 for c in there)
        for c in missing:
            await die.host_up(c)
            await die.link_up(c)
            assert await die.aon(LINK, c) & 0xF == ST_ACTIVE
            await die.enable(c)
            await die.works(c, 100)
        for c in die.all:
            await die.drain(c)
            assert die.get("n_lost", c) == 0 and die.get("n_refused", c) == 0
        assert die.one("ready")
        for c in die.all:                           # the next round begins with a new start of the die
            await die.host_down(c)
    die.quiet_check()


@cocotb.test()
async def test_straps(dut):
    """STRAP[3:0] and CHIPID[2:0] in register 0x244, every wire on its place: taken over anew by every RESETSB_n, kept through RESETBD_n and
    while the die runs, whatever the pins do then (header of hbf_aon; table 6, note 3 leaves it open)."""
    die = Die(dut)
    rng = die.rng

    async def shows(want, when):
        for c in die.all:
            v = await die.aon(DIE, c)
            assert (v >> 8 & 0xF, v >> 12 & 7) == want and v & 0x8080 == 0, f"{when}, channel {c}: STRAP, CHIPID {want}, register {v:#x}"

    async def others(want):
        """The pins say something else in every bit, then anything."""
        dut.strap.value, dut.chipid.value = want[0] ^ 0xF, want[1] ^ 7
        await Timer(rng.randint(100, 1000), "ns")
        dut.strap.value, dut.chipid.value = rng.getrandbits(4), rng.getrandbits(3)
        await Timer(100, "ns")

    async def again(want):
        """RESETSB_n with these pins."""
        dut.resetsb_n.value = 0
        await die.until(lambda: not die.one("phy_sb_rst_n"), 3000, "RESETSB_n takes effect")
        dut.strap.value, dut.chipid.value = want
        await Timer(1, "us")
        dut.resetsb_n.value = 1
        await die.until(lambda: die.one("phy_sb_rst_n"), 3000, "sideband out of reset")
    want = (5, 2)
    await die.start()
    dut.strap.value, dut.chipid.value = want
    await die.pins_up()
    await shows(want, "after power-up")
    await others(want)
    await shows(want, "the pins have changed since")
    await die.volts_up()
    await die.pulse_bd()
    await die.restart()
    assert die.one("ready")
    await shows(want, "after RESETBD_n")
    await others(want)
    await die.pulse_bd()
    await die.restart()
    await shows(want, "after the second RESETBD_n")
    for c in die.all:
        await die.works(c, 20)
        await die.drain(c)
    await again(want)
    await shows(want, "after RESETSB_n")
    for i in range(7):                              # one wire at a time, so none can be exchanged with another
        want = (1 << i & 0xF, 1 << i >> 4)
        await again(want)
        await shows(want, "after RESETSB_n with other pins")
        await others(want)
        await shows(want, "the pins have changed since")
    await die.volts_up()
    await die.pulse_bd()
    await die.restart()
    await shows(want, "after the last start")
    die.quiet_check()


@cocotb.test()
async def test_two_sideband_resets(dut):
    """Table 23: RESETSB_n low for 1 us (tRSTW), high for 1 us (tRSTH) and low for 1 us again, with a reference clock of 100 and of 200 MHz, at
    power-up and out of full work. Both are carried out, the sideband answers behind each of them, and one RESETBD_n makes one clean start."""
    PWR = 0x018                                     # a register of every channel in the always-on part that can be written
    die = Die(dut)
    full = (1 << die.n) - 1
    falls = 0

    async def count():
        nonlocal falls
        while True:
            await FallingEdge(dut.phy_sb_rst_n)
            falls += 1

    async def pulse():
        """1 us low and 1 us high; as soon as the sidebands are alive all channels read, then write a register."""
        dut.resetsb_n.value = 0
        await Timer(1, "us")
        dut.resetsb_n.value = 1
        end = cocotb.utils.get_sim_time("ns") + 1000
        await die.until(lambda: die.one("phy_sb_rst_n"), 500, "sideband out of reset", 5)
        assert await die.every(lambda c: die.rd(c, PWR if c else VOLT_OK)) == [(SC_OK, 0)] * die.n, "a register has kept its value"
        assert await die.every(lambda c: die.wr(c, PWR if c else VOLT_OK, 1)) == [(SC_OK, 0)] * die.n
        await Timer(max(1, end - cocotb.utils.get_sim_time("ns")), "ns")
    await die.start()
    cocotb.start_soon(count())
    for half in (5000, 2500):
        for running in (False, True):
            if running:
                assert await die.every(lambda c: die.wr(c, PWR, 1)) == [(SC_OK, 0)] * die.n
                die.traffic(1)
                await Timer(2, "us")
            else:                                   # everything is switched off, then the always-on supply comes
                dut.por_n.value, dut.vdd_ok.value, dut.resetsb_n.value = 0, 0, 0
                dut.ref_half.value = half
                await Timer(2, "us")
                await die.pins_up()
                await Timer(1, "us")
            before = falls
            await pulse()
            await pulse()
            assert falls == before + 2, f"RESETSB_n was carried out {falls - before} times"
            die.traffic(0)
            # "voltages are ready" stands in its register, but RESETBD_n has not been low since: nothing starts
            for c in die.all:
                assert await die.aon(STS, c) == 1 and await die.aon(CAUSE, c) == 0
            assert not die.one("ready") and die.one("phy_mb_rst_n") == 0
            starts = [die.get("s_starts", c) for c in die.all]
            await die.volts_up()
            await die.pulse_bd()
            await die.restart()
            assert die.one("ready") and die.one("s_was_cold") == (0 if running else full)
            for c in die.all:
                assert await die.aon(CAUSE, c) == 0
                await die.works(c, 50)
                await die.drain(c)
            assert [die.get("s_starts", c) for c in die.all] == [n + 1 for n in starts], "more than one start"
    die.quiet_check()


@cocotb.test()
async def test_heat(dut):
    """9.2, table 7: temperature ranges, CATTRIP (static, low during the start), shutdown shows as a link error."""
    die = Die(dut)
    await die.start()
    # hot already at power-up: CATTRIP stays low until the start is over
    dut.tj.value = 195
    die.put("c_boot", 2000)
    await die.pins_up()
    await die.volts_up()
    await die.pulse_bd()
    for c in die.all:
        await die.host_up(c)
    while not die.one("ready"):
        assert not die.one("cattrip"), "CATTRIP during the start"
        await Timer(10, "ns")
    await die.until(lambda: die.one("cattrip"), 200, "CATTRIP after the start", 10)
    assert await die.aon(DIE) & 0xF == 0xB and die.one("temp_range") == 2
    dut.tj.value = 100
    await die.until(lambda: not die.one("cattrip"), 500, "CATTRIP falls", 10)
    for c in die.all:
        await die.link_up(c)
        await die.enable(c)
    # normal, light, severe, back
    for tj, kind in ((169, 0), (170, 1), (189, 1), (190, 2), (209, 2), (185, 1), (100, 0)):
        dut.tj.value = tj
        await Timer(300, "ns")
        assert die.one("temp_range") == kind and die.one("cattrip") == (kind == 2), tj
        assert (await die.aon(DIE)) >> 1 & 7 == (kind == 2) | kind << 1
        assert all(die.get("h_state", c) == ST_ACTIVE for c in die.all)
    # CATTRIP is one pin for all channels and does not blink when one of them is reset
    dut.tj.value = 195
    await die.until(lambda: die.one("cattrip"), 500, "CATTRIP", 10)
    watch = cocotb.start_soon(die.stays(lambda: die.one("cattrip"), 8000, "CATTRIP falls when a single channel is reset", 10))
    await die.bucr(1, 2)
    await watch
    assert (await die.rd(1, TMON, mmio=1))[1] & 1, "CES outlives a reset of the channel (l. 3136)"
    dut.tj.value = 100
    await die.until(lambda: not die.one("cattrip"), 500, "CATTRIP falls", 10)
    # bytes of TMON that are not written leave CES alone (errata D11)
    for tag, (be, left) in enumerate(((0b0010, 1), (0b1110, 1), (0b0001, 0))):
        await die.inject(1, packet(0b00001, TMON, 0, tag, be))
        await Timer(2, "us")
        assert (await die.rd(1, TMON, mmio=1))[1] & 1 == left
    # shutdown: all links go down, the sideband tells why
    await die.enable(1)
    for c in die.all:
        await die.works(c)
    dut.tj.value = 215
    for c in die.all:
        await die.until(lambda: die.get("h_state", c) == ST_ERROR, 2000, f"link error of channel {c}", 10)
        assert die.get("h_cause", c) in (1, 2)
        assert (await die.aon(LINK, c)) & 0x7F == 0x2A, "the protocol layer has asked for it"
        assert die.event(c, 4) == 1
    assert await die.aon(DIE) & 0xF == 0xF and die.one("temp_range") == 3 and die.one("cattrip")
    # cool again: CATTRIP stays high, the die is still off. RESETBD_n brings everything back, the tables are still there
    dut.tj.value = 100
    await die.stays(lambda: die.one("cattrip") and die.one("temp_range") == 3, 3000, "CATTRIP during the shutdown", 10)
    await die.pulse_bd()
    await die.restart()
    assert die.one("ready") and not die.one("cattrip") and die.one("temp_range") == 0 and die.one("s_was_cold") == 0
    for c in die.all:
        await die.works(c)
        await die.drain(c)
    die.quiet_check()


@cocotb.test()
async def test_power_down(dut):
    """7.4, figure 32: supplies away after an orderly stop, and without one; what the next start is told."""
    die = Die(dut)
    await die.power_up()
    dut.tr_wr_pm.value = 300
    full = (1 << die.n) - 1
    for c in die.all:
        await die.works(c)
    # orderly: end the commands, EN = 0, wait for SHST = 2, take the voltages back, RESETBD_n low, supplies away
    for c in die.all:
        await die.drain(c)
        assert await die.aon(STOPPED) == (1 << c) - 1
        assert (await die.wr(c, BUCC, 0, mmio=1))[0] == SC_OK
        await die.until(lambda: die.get("s_shst", c) == 2, 10_000, "the stop is complete")
        await Timer(200, "ns")
    assert await die.aon(STOPPED) == full and await die.aon(RUNS) == 0
    assert (await die.wr(0, VOLT_OK, 0))[0] == SC_OK
    await die.until(lambda: not die.one("ready") and die.one("phy_mb_rst_n") == 0, 1000, "everything is held")
    dut.resetbd_n.value = 0
    dut.vdd_ok.value = 0
    await Timer(5, "us")
    assert await die.aon(KEPT) == 0 and await die.aon(DIE) & 0x7F == 0x20
    # only the supplies were away: the start needs the word of the host and the pulse again, and it is a cold one
    dut.resetbd_n.value = 1
    dut.vdd_ok.value = 1
    await die.stays(lambda: die.one("phy_mb_rst_n") == 0, 3000, "started without the word of the host")
    await die.volts_up()
    await die.pulse_bd()
    await die.restart()
    assert die.one("s_was_cold") == full
    # RESETSB_n alone: the RAMs keep the tables
    for c in die.all:
        await die.works(c)
        await die.drain(c)
    dut.resetsb_n.value = 0
    await die.until(lambda: not die.one("phy_sb_rst_n"), 3000, "RESETSB_n takes effect")
    assert die.one("s_in_reset") == full
    await Timer(1, "us")
    dut.resetsb_n.value = 1
    await die.until(lambda: die.one("phy_sb_rst_n"), 3000, "sideband out of reset")
    assert await die.aon(VOLT_OK) == 0 and await die.aon(CAUSE) == 0
    await die.volts_up()
    await die.pulse_bd()
    await die.restart()
    assert die.one("s_was_cold") == 0
    # The word taken back, and a dip between two edges of the reference clock. The detector says nothing at all or not for long.
    for dip in (False, True):
        if dip:
            await FallingEdge(dut.refclk)
            dut.vdd_ok.value = 0
            await Timer(1, "ns")
            dut.vdd_ok.value = 1
        else:
            assert (await die.wr(0, VOLT_OK, 0))[0] == SC_OK
        await die.until(lambda: not die.one("ready") and die.one("phy_mb_rst_n") == 0, 1000, f"held after {'a dip' if dip else 'the word of the host'}")
        assert await die.aon(KEPT) == 0 and await die.aon(VOLT_OK) == 0
        await die.volts_up()
        await die.pulse_bd()
        await die.restart()
        assert die.one("s_was_cold") == full
    # the supplies fail in full work: everything is held at once, and the next start is a cold one
    for c in die.all:
        await die.works(c)
    dut.vdd_ok.value = 0
    await die.until(lambda: not die.one("ready") and die.one("phy_mb_rst_n") == 0, 1000, "held after a loss of power")
    dut.vdd_ok.value = 1
    await die.pulse_bd()
    await die.stays(lambda: die.one("phy_mb_rst_n") == 0, 3000, "started without the word of the host")
    assert await die.aon(VOLT_OK) == 0
    die.traffic(0)
    await die.volts_up()
    await die.pulse_bd()
    await die.restart()
    assert die.one("s_was_cold") == full
    # everything is switched off, also the always-on supply
    dut.por_n.value = 0
    dut.vdd_ok.value = 0
    dut.resetsb_n.value = 0
    await Timer(2, "us")
    assert not die.one("ready") and not die.one("phy_sb_rst_n")
    await die.pins_up()
    await die.volts_up()
    await die.pulse_bd()
    await die.restart()
    assert die.one("s_was_cold") == full
    for c in die.all:
        await die.works(c)
        await die.drain(c)
    die.quiet_check()


@cocotb.test()
async def test_silent_registers(dut):
    """The registers of a channel do not answer: the sideband says so and stays usable; late answers do no harm."""
    die = Die(dut)
    await die.power_up()
    dut.ref_half.value = 5000                       # 100 MHz: with a faster clock the channel is back before the bench's request arrives
    for i in die.all:
        die.traffic(1, i)
    c = 1
    die.put("c_hang", 1, c)
    assert (await die.rd(c, REG_KEEP, mmio=1))[0] == SC_CA
    t0 = cocotb.utils.get_sim_time("ns")
    for wide in (0, 1):                             # the old one is still there: at once
        assert (await die.rd(c, REG_CAP, mmio=1, wide=wide))[0] == SC_CA
    assert cocotb.utils.get_sim_time("ns") - t0 < 2000
    assert await die.aon(STS, c) == 0x61, "always-on registers do not depend on it"
    for i in die.all:
        if i != c:
            assert (await die.rd(i, REG_CAP, mmio=1)) == (SC_OK, 0x01020304)
    die.put("c_hang", 0, c)
    await Timer(1, "us")
    assert (await die.rd(c, REG_CAP, mmio=1)) == (SC_OK, 0x01020304)
    # again, and now the channel is reset while an access is under way: it ends at once
    die.put("c_hang", 1, c)
    await die.drain(c)
    await die.main_reg(c, 1, BUCR, RESET_KEY | 2)
    wait = cocotb.start_soon(die.rd(c, REG_CAP, mmio=1))
    sc, _ = await wait
    assert sc == SC_CA
    die.put("c_hang", 0, c)
    await die.until(lambda: not die.get("phy_mb_rst_n", c), 20_000, "reset of the channel", 20)
    assert (await die.rd(c, REG_CAP, mmio=1))[0] == SC_CA, "registers of a channel in reset"
    await die.follow(c, True)
    assert (await die.rd(c, REG_CAP, mmio=1)) == (SC_OK, 0x01020304)
    await die.enable(c)
    await die.works(c, 100)
    # the host gives up when no completion comes at all
    dut.cfg_sb_lose.value = 0xFFFFFFFF
    assert (await die.rd(c, REG_CAP, mmio=1))[0] == SC_TIME
    dut.cfg_sb_lose.value = 0
    assert (await die.rd(c, REG_CAP, mmio=1)) == (SC_OK, 0x01020304)
    for i in die.all:
        await die.drain(i)
    die.quiet_check()


@cocotb.test()
async def test_pins_during_bucr(dut):
    """RESETBD_n and RESETSB_n at any moment of a BUCR: the pin wins, and nothing of the old request is carried out later."""
    die = Die(dut)
    await die.power_up()
    rng = die.rng
    for n in range(9):
        for c in die.all:
            await die.works(c, 5)
        for c in rng.sample(list(die.all), die.n):
            await die.bucr(c, rng.randrange(3), main=rng.random() < 0.5, recover=False)
        await Timer(rng.randrange(0, 2500), "ns")
        if n % 3 == 2:
            dut.resetsb_n.value = 0
            await Timer(1000, "ns")
            dut.resetsb_n.value = 1
            await die.until(lambda: not die.one("phy_sb_rst_n"), 3000, "RESETSB_n takes effect")
            await die.until(lambda: die.one("phy_sb_rst_n"), 3000, "sideband out of reset")
            assert await die.aon(VOLT_OK) == 0
            await die.volts_up()
        await die.pulse_bd()
        await die.restart()
        starts = [die.get("s_starts", c) for c in die.all]
        for c in die.all:
            assert await die.aon(CAUSE, c) == (0 if n % 3 == 2 else 1)
            await die.works(c, 20)
        await Timer(5, "us")
        assert starts == [die.get("s_starts", c) for c in die.all], "an old request was carried out"
        assert die.one("s_was_cold") == 0 and die.one("ready")
    for c in die.all:
        await die.drain(c)
    die.quiet_check()


@cocotb.test()
async def test_random(dut):
    """Everything at once: every channel with a life of its own, disturbed links, and now and then a pin or the supplies."""
    die = Die(dut)
    rng = die.rng
    await die.power_up()
    dut.cfg_lat.value, dut.cfg_sb_lat.value = rng.randint(1, 40), rng.choice([10, 60, 120, 400])
    clean = rng.random() < 0.4                          # BUCR 00 needs a link without repeats at that moment (see test_bucr)
    count = {}
    parked = [0] * die.n                                # epoch up to which a channel has given up its work
    play, keep = [None] * die.n, [None] * die.n
    state = {"calm": True, "end": False}
    past = [[] for _ in die.all]

    async def weather():
        while not state["end"]:
            dut.cfg_err.value = 0 if clean else rng.choice([0, 0, 1 << 20, 1 << 25])
            dut.cfg_trdy_pm.value, dut.tr_wr_pm.value = rng.choice([0, 50, 400]), rng.choice([0, 200, 1000])
            dut.tr_gap_pm.value, dut.tr_stall_pm.value = rng.choice([0, 0, 800]), rng.choice([0, 0, 500])
            dut.tr_len.value, dut.tr_mo.value = rng.choice([1, 8, 64]), rng.choice([2, 16, 60])
            if not clean and rng.random() < 0.5:
                die.put("do_retrain", rng.getrandbits(1), rng.randrange(die.n))
                await Timer(5, "ns")
                die.put("do_retrain", 0)
            await Timer(rng.randint(1000, 12_000), "ns")

    async def ready_stays():
        while not state["end"]:
            assert die.one("ready") or not state["calm"], "READY falls although only single channels were reset"
            await Timer(50, "ns")

    async def action(c, kind):
        main = rng.random() < 0.5 and kind != "dead"
        if kind == "work":
            await die.works(c, rng.randint(5, 60), 400_000)
        elif kind == "registers":
            for _ in range(rng.randint(1, 5)):
                reg, table = rng.choice([(REG_PLAY, play), (REG_KEEP, keep)])
                v = rng.getrandbits(32) if table[c] is None or rng.random() < 0.5 else None
                if v is not None:
                    table[c] = None                     # unknown, unless the answer says that it was carried out
                    st = (await die.main_reg(c, 1, reg, v) if main else await die.wr(c, reg, v, mmio=1))[0]
                    table[c] = v if st == 0 else None
                else:
                    st, got = await die.main_reg(c, 0, reg) if main else await die.rd(c, reg, mmio=1)
                    assert got == table[c], f"channel {c}, register {reg:#x}: {got} instead of {table[c]}"
                assert st == 0, f"channel {c}, register {reg:#x}: status {st}"
        elif kind == "interrupt":
            level = 1 - die.get("c_irq", c)
            die.put("c_irq", level, c)
            await die.until(lambda: die.get("h_irq", c) == level, 20_000, f"interrupt of channel {c}", 20)
        elif kind == "orderly" or kind == "rough":
            how = rng.randrange(0 if clean and kind == "orderly" else 1, 3)
            if kind == "orderly":
                await die.drain(c, 200_000)
                await Timer(1, "us")                    # the last credits have to get through
            if how == 2:
                play[c] = None
            past[c].append(f"BUCR {how} over the {'main band' if main else 'sideband'}")
            await die.bucr(c, how, main)
            if (await die.aon(CAUSE, c)) >= 6:
                play[c] = 0
                await die.until(lambda: die.get("s_run", c), 100_000, f"channel {c} runs")
                await die.enable(c)
        elif kind == "dead":
            if rng.random() < 0.5:
                die.put("do_linkerror", 1, c)
                await Timer(5, "ns")
                die.put("do_linkerror", 0, c)
            else:
                await die.host_down(c)
            await Timer(rng.randint(500, 5000), "ns")
            assert (await die.aon(LINK, c)) & 0xF == ST_ERROR
            await die.bucr(c, 1, recover=False)
            await Timer(rng.randint(500, 5000), "ns")
            await die.host_down(c)
            await die.host_up(c)
            await die.link_up(c)
            if (await die.aon(CAUSE, c)) == 7:          # the flash did not end its work in time
                play[c] = 0
                await die.until(lambda: die.get("s_run", c), 100_000, f"channel {c} runs")
                await die.enable(c)

    async def life(c):
        while not state["end"]:
            epoch = die.epoch
            kind = rng.choice(["work"] * 4 + ["registers"] * 4 + ["interrupt"] * 2 + ["orderly", "rough", "dead"])
            past[c].append(f"{cocotb.utils.get_sim_time('ns'):.0f} {kind}")
            try:
                await action(c, kind)
                count[kind] = count.get(kind, 0) + 1
            except Interrupted:
                pass
            except AssertionError:
                if epoch == die.epoch:
                    dut._log.error(f"channel {c} at last: {', '.join(past[c][-4:])}")
                    raise
            if epoch != die.epoch:
                play[c] = None
                parked[c] = die.epoch
                while not state["calm"]:
                    await Timer(100, "ns")

    tasks = [cocotb.start_soon(f) for f in [weather(), ready_stays()] + [life(c) for c in die.all]]
    for n in range(4):
        await Timer(rng.randint(30, 70), "us")
        kind = rng.choice(["pin", "pin", "sideband", "supply"])
        state["calm"] = False
        die.epoch += 1
        if kind == "supply":
            dut.vdd_ok.value = 0
            await Timer(rng.randint(500, 3000), "ns")
            dut.vdd_ok.value = 1
        elif kind == "sideband":
            dut.resetsb_n.value = 0
            await Timer(rng.randint(1000, 3000), "ns")
            dut.resetsb_n.value = 1
            await Timer(3, "us")
        if kind == "pin":
            await die.pulse_bd(rng.randint(1000, 3000))
        for c in die.all:
            await die.until(lambda: parked[c] == die.epoch, 300_000, f"the work of channel {c} ends")
        if kind != "pin":
            keep = [None if kind == "supply" else v for v in keep]
            await die.volts_up()
        # Some channels may have made a new link in the meantime: the NPU takes all its ends down, and then the pin once more
        for c in die.all:
            await die.host_down(c)
        await die.pulse_bd()
        dut.cfg_err.value = 0
        await die.restart()
        assert die.one("ready")
        assert die.one("s_was_cold") == ((1 << die.n) - 1 if kind == "supply" else 0), kind
        for c in die.all:
            assert (await die.rd(c, REG_PLAY, mmio=1))[1] == 0
        count[kind] = count.get(kind, 0) + 1
        state["calm"] = True
    await Timer(40, "us")
    state["end"] = True
    for t in tasks:
        await t
    dut.cfg_err.value, dut.tr_gap_pm.value, dut.tr_stall_pm.value = 0, 0, 0
    for c in die.all:
        await die.works(c)
        await die.drain(c, 200_000)
    dut._log.info(f"{'without' if clean else 'with'} damaged flits: {dict(sorted(count.items()))}")
    die.quiet_check()
