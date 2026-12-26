"""The die level with the real flash channel (run.py real): start, resets, heat and interrupt through all of the die.

The core dies are the model tb/hbf_boot/nand_full.sv, delivered without data; only the link core is a stand-in, with run.py whole not even that. Every line
that is read is compared with what was written; the pages are written in the order in which a flash takes them. Channel 0 works, others run beside it.
"""
import cocotb
from cocotb.triggers import Timer

from host import AON, BUCC, BUCSTS, CAUSE, DIE, FATAL, ISTAT, KEPT, LINK, RUNS, SC_OK, ST_ACTIVE, ST_ERROR, STOPPED, TMON, VOLT_OK, Die, packet

BUSY, ERASED, SEVERE = 2, 7, 9                                          # AxUSER status, table 12
STAT, IMASK, SCRATCH, LOCKOUT, NERR, NLINK, TIME = 0x350, 0x374, 0x3F8, 0x140, 0x380, 0x384, 0x390
HEAT, LINKED = 1 << 7, 1 << 8                                           # causes of the interrupt
ORDERED = 3                                                             # tr_units: whole pages one after the other


async def begin(die):
    """From no supply to a running channel, a new device."""
    d = die.dut
    await die.start()
    d.tr_units.value, d.tr_wr_pm.value, d.tr_mo.value, d.tr_len.value = ORDERED, 1000, 8, 64
    await die.pins_up()
    # only the sideband is alive: registers of the always-on part, none of the channel
    assert await die.aon(RUNS) == 0 and await die.aon(FATAL) == 0
    assert (await die.wr(0, 0x018, 0x600D_CAFE))[0] == SC_OK and await die.aon(0x018) == 0x600D_CAFE
    await die.volts_up()
    await die.pulse_bd()
    await die.host_up(0)
    await die.link_up(0)
    assert not die.one("ready"), "READY before the channel has started"


async def filled(die, pages):
    """The host writes so many pages and nothing else."""
    die.dut.tr_wr_pm.value = 1000
    await die.works(0, pages, 400_000)
    await die.drain(0, 200_000)
    assert die.get("n_refused", 0) == 0, "a page was refused"


async def readable(die, reads=150):
    """All that was written stands: bursts at random places, compared by the NPU end."""
    die.dut.tr_wr_pm.value = 0
    await die.works(0, reads, 400_000)
    await die.drain(0)
    assert die.get("n_refused", 0) == 0, "a page cannot be read"


@cocotb.test()
async def test_real_start(dut):
    """7.4 with the real start of a channel; registers, status and interrupt on both ways; then data."""
    die = Die(dut)
    await begin(die)
    st, _ = await die.cmd(0, 0, 0)
    assert st == BUSY, f"a flash command during the start: status {st}"
    t = await die.until(lambda: die.one("ready"), 2_000_000, "READY")
    dut._log.info(f"READY {t} ns after the link")
    assert await die.aon(RUNS) == (1 << die.n) - 1 and await die.aon(FATAL) == 0 and await die.aon(DIE) & 1
    assert await die.rd(0, BUCSTS, mmio=1) == (SC_OK, 1) and await die.main_reg(0, 0, BUCSTS) == (0, 1)
    assert (await die.rd(0, STAT, mmio=1))[1] >> 10 & 7 == 1, "a new device"
    st, _ = await die.cmd(0, 0, 0)
    assert st == BUSY, f"a flash command before EN: status {st}"
    # an interrupt: the cause is there first, the mask lets it through
    assert not die.get("h_irq", 0)
    assert (await die.wr(0, IMASK, 1 << 11, mmio=1))[0] == SC_OK                     # ready
    await die.until(lambda: die.get("h_irq", 0), 2000, "interrupt of the start", 10)
    assert (await die.rd(0, ISTAT, mmio=1))[1] >> 11 & 1
    assert (await die.main_reg(0, 1, ISTAT, 1 << 11))[0] == 0
    await die.until(lambda: not die.get("h_irq", 0), 2000, "the interrupt ends", 10)
    await die.enable(0)
    now = lambda: cocotb.utils.get_sim_time("us")
    clock, begun = (await die.rd(0, TIME, mmio=1))[1], now()
    assert (await die.cmd(0, 0, 0))[0] == ERASED
    await filled(die, 40)
    # reads and writes at the same time, registers on both ways in between
    dut.tr_wr_pm.value, dut.tr_len.value = 200, 32
    die.traffic(1)
    for _ in range(6):
        v = die.rng.getrandbits(32)
        assert (await die.main_reg(0, 1, SCRATCH, v))[0] == 0 and await die.rd(0, SCRATCH, mmio=1) == (SC_OK, v)
        assert (await die.wr(0, SCRATCH, v ^ 0xFFFF, mmio=1))[0] == SC_OK and await die.main_reg(0, 0, SCRATCH) == (0, v ^ 0xFFFF)
        await Timer(1, "us")
    await die.drain(0, 200_000)
    await readable(die)
    # BUCC.SSG says how long a cycle is: the clock of the log counts microseconds at every speed grade, as well as the lclk of this bench allows
    clock, real = (await die.rd(0, TIME, mmio=1))[1] - clock, now() - begun
    assert real > 20 and abs(clock - real) < 2 + 0.03 * real, f"the clock of the log went on by {clock} us in {real:.1f} us"
    dut._log.info(f"{die.get('n_wr', 0)} pages written, {die.get('n_rd', 0)} reads, {die.get('n_beats', 0)} beats compared; {clock} us in {real:.1f} us")
    die.quiet_check()


@cocotb.test()
async def test_real_resets(dut):
    """Every kind of reset while the real channel holds data: only a power cut without a stop may cost something."""
    die = Die(dut)
    await begin(die)
    await die.until(lambda: die.one("ready"), 2_000_000, "READY")
    await die.enable(0)
    assert die.get("s_was_cold", 0) == 1
    await filled(die, 48)
    for kind in (0, 1, 2):
        starts = die.get("s_starts", 0)
        await die.bucr(0, kind, main=bool(kind & 1))
        assert await die.aon(CAUSE) == 4 + kind and die.get("s_starts", 0) == starts + (kind == 2)
        assert die.one("ready"), "READY belongs to the stack and stays"
        if kind == 2:
            assert await die.aon(KEPT) == (1 << die.n) - 1 and not die.get("s_was_cold", 0), "the block tables were thrown away"
            await die.until(lambda: die.get("s_run", 0), 400_000, "the channel runs again")
            await die.enable(0)
        await readable(die, 60)
        await filled(die, 8)
    # the link breaks down under full traffic; the channel gets rid of the commands by itself and tells of it
    assert (await die.wr(0, IMASK, LINKED, mmio=1))[0] == SC_OK
    assert (await die.wr(0, ISTAT, 0x7FFF, mmio=1))[0] == SC_OK
    dut.tr_wr_pm.value = 300
    await die.works(0, 40, 400_000)
    lost = die.get("n_lost", 0)
    die.put("do_linkerror", 1, 0)
    await Timer(5, "ns")
    die.put("do_linkerror", 0, 0)
    await die.until(lambda: die.get("h_irq", 0), 4000, "interrupt of the link", 10)
    assert die.get("h_state", 0) == ST_ERROR and await die.rd(0, BUCSTS, mmio=1) == (SC_OK, 1), "the channel lives on"
    await die.recover(0)
    assert die.get("n_lost", 0) > lost
    await filled(die, 12)
    await readable(die)
    # RESETBD_n, warm
    await die.pulse_bd()
    await die.restart()
    assert die.one("ready") and not die.one("s_was_cold") and await die.aon(CAUSE) == 1
    await readable(die, 60)
    # figure 32: EN = 0 in all channels, wait for the stop, supplies away; everything is there after the next start
    v = await die.every(lambda c: die.rd(c, BUCC, mmio=1))
    assert all(sc == SC_OK for sc, _ in await die.every(lambda c: die.wr(c, BUCC, v[c][1] & ~1, mmio=1)))
    await die.until(lambda: all(die.get("s_shst", c) == 2 for c in die.all), 2_000_000, "the channels stop")
    await Timer(1, "us")
    assert await die.aon(STOPPED) == (1 << die.n) - 1
    dut.resetbd_n.value = 0
    await Timer(1, "us")
    dut.vdd_ok.value = 0
    await Timer(2, "us")
    await die.volts_up()
    dut.resetbd_n.value = 1
    await die.every(die.host_down)
    await die.every(die.host_up)
    await die.every(die.link_up)
    assert die.one("s_was_cold") == (1 << die.n) - 1
    await die.until(lambda: die.one("ready"), 2_000_000, "READY after the supplies were away")
    assert (await die.rd(0, STAT, mmio=1))[1] >> 10 & 7 == 3, "started from what the stop has saved"
    await die.enable(0)
    await readable(die)
    await filled(die, 8)
    die.quiet_check()


@cocotb.test()
async def test_real_heat(dut):
    """9.2 with the real sensor logic: light, severe with CATTRIP, shutdown: orderly stop, link down, until RESETBD_n."""
    die = Die(dut)
    await begin(die)
    await die.until(lambda: die.one("ready"), 2_000_000, "READY")
    await die.enable(0)
    await filled(die, 32)
    assert (await die.wr(0, IMASK, HEAT, mmio=1))[0] == SC_OK
    dut.tj.value = 180                                                  # 90 C, light throttling
    await die.until(lambda: die.one("temp_range") == 1, 20_000, "light throttling")
    assert not die.one("cattrip")
    await die.until(lambda: die.get("h_irq", 0), 20_000, "interrupt because of the heat")
    await readable(die, 20)
    dut.tj.value = 200                                                  # 100 C and more: severe
    await die.until(lambda: die.one("cattrip"), 20_000, "CATTRIP")
    assert die.one("temp_range") == 2
    assert (await die.cmd(0, 0, 0, ns=200_000))[0] == SEVERE
    assert (await die.rd(0, TMON, mmio=1))[1] & 1, "CES"
    assert die.get("h_state", 0) == ST_ACTIVE
    dut.tj.value = 212                                                  # shutdown
    await die.until(lambda: die.one("temp_range") == 3, 20_000, "shutdown")
    await die.until(lambda: die.get("h_state", 0) == ST_ERROR, 5000, "the link goes down")
    await die.until(lambda: all(die.get("s_shst", c) == 2 for c in die.all), 2_000_000, "orderly stop because of the heat")
    dut.tj.value = 100
    await die.stays(lambda: die.one("cattrip") and die.one("temp_range") == 3, 3000, "CATTRIP during the shutdown", 10)
    await die.pulse_bd()
    await die.host_down(0)
    await die.host_up(0)
    await die.link_up(0)
    await die.until(lambda: die.one("ready"), 2_000_000, "READY after the shutdown")
    assert not die.one("cattrip") and die.one("temp_range") == 0
    await die.enable(0)
    await readable(die)
    await filled(die, 8)
    die.quiet_check()


@cocotb.test()
async def test_real_always_on(dut):
    """5.9.1 over the main band (ADMIN 0x20 with MMIO = 0), the real registers of the channel in between, while the flash is read: the same values as over the
    sideband, what is written over one way is read over the other, and from 0x400 on there is nothing."""
    die = Die(dut)
    await begin(die)
    await die.until(lambda: die.one("ready"), 2_000_000, "READY")
    await die.enable(0)
    await filled(die, 24)
    dut.tr_wr_pm.value = 0
    die.traffic(1)
    rng, state = die.rng, range(LINK, LINK + 0x18, 4)                   # of the link: state and errors; its flits are counted all the time
    unused = rng.sample([a for a in range(0, 0x400, 4) if a not in AON and not LINK <= a < LINK + 0x20], 12)

    async def same(a):
        st, v = await die.main_reg(0, 0, a, mmio=0)
        side = await die.aon(a)
        assert (st, v) == (0, side), f"register {a:#x}: status {st}, {v:#x} over the main band, {side:#x} over the sideband"
        return v
    want = {a: await same(a) for a in rng.sample([*AON, *state, *unused], len(AON) + len(state) + len(unused))}
    first = {a: v for a, (v, _) in AON.items() if v is not None} | {0x018: 0x600D_CAFE}         # written in begin()
    assert {a: v for a, v in want.items() if a in first} == first
    assert not any(want[a] for a in unused) and want[LINK] & 0xF == ST_ACTIVE
    # everything is written, by turns over both ways; VOLT_OK would take the die down
    todo = [a for a in want if a != VOLT_OK]
    for i, a in enumerate(rng.sample(todo, len(todo))):
        v, rw = rng.getrandbits(32), AON.get(a, (0, 0))[1]
        st = (await die.main_reg(0, 1, a, v, mmio=0))[0] if i % 2 else (await die.wr(0, a, v))[0]
        want[a] = want[a] & ~rw | v & rw
        assert st == 0 and await same(a) == want[a], f"register {a:#x} after writing {v:#x}"
        if rw and a == 0x010:                                           # MADDR: the window of the MMIO registers has moved, for this channel only
            assert await die.rd(0, want[a] & 0xFF000 | SCRATCH, mmio=1) == (SC_OK, 0)
            assert (await die.main_reg(0, 1, a, 0, mmio=0))[0] == 0
            want[a] = 0
    assert {a: await same(a) for a in want} == want
    for a in (0x400, 0x404, rng.randrange(0x400, 1 << 20, 4)):
        for we in (0, 1):
            assert (await die.main_reg(0, we, a, 0, mmio=0))[0] == 1, f"there is no always-on register {a:#x}"
    await die.drain(0)
    assert die.get("n_refused", 0) == 0
    die.quiet_check()


@cocotb.test()
async def test_real_link_counters(dut):
    """ADMIN 0x09 (l. 1486) and the registers 0x300 to 0x31C tell what has happened at the link: five damaged flits to the base die, three to the NPU, two
    retrainings, all under traffic. The counters of the NPU's own adapter are the witness."""
    die = Die(dut)
    await begin(die)
    await die.until(lambda: die.one("ready"), 2_000_000, "READY")
    await die.enable(0)
    await filled(die, 24)
    CRC, GAP, AGAIN, TRAIN, SIDE, SENT, CAME = range(7)                 # 0x304 to 0x31C

    async def counters():
        """Base die, over both ways, and NPU. Nothing is under way."""
        await Timer(3, "us")
        low = [await die.aon(LINK + 4 * i) for i in range(8)]
        st, v = await die.cmd(0, 0, 0x09, 0b010, bits=256)
        main = [v >> 32 * i & 0xFFFFFFFF for i in range(8)]
        await Timer(1, "us")
        high = [await die.aon(LINK + 4 * i) for i in range(8)]
        assert st == 0 and main[:6] == low[:6] == high[:6], f"status {st}: {main} over the main band, {low} and {high} over the sideband"
        assert all(a <= b <= c for a, b, c in zip(low[6:], main[6:], high[6:])) and low[7] < main[7], "the command itself has come in flits"
        npu = die.fields("h_link", 0)
        assert (high[1 + SENT], high[1 + CAME]) == (npu[CAME], npu[SENT]), "every flit has arrived once"
        return high[1:], npu
    old = await counters()
    dut.tr_wr_pm.value = 300
    die.traffic(1)
    for i, to_die in enumerate((1, 0, 1, 1, 0, 1, 0, 1)):
        n = die.fields("h_link", 0)
        die.turn("bad_n" if to_die else "bad_d", 0)
        k = AGAIN if to_die else CRC
        await die.until(lambda: die.fields("h_link", 0)[k] == n[k] + 1, 20_000, "the damaged flit is asked for again", 10)
        await Timer(1, "us")
        if i in (2, 5):
            die.put("do_retrain", 1, 0)
            await Timer(2, "ns")
            die.put("do_retrain", 0, 0)
            await die.until(lambda: die.fields("h_link", 0)[TRAIN] == n[TRAIN] + 1 and die.get("h_state", 0) == ST_ACTIVE, 20_000, "retrained", 10)
    await die.drain(0, 200_000)
    new = await counters()
    base, npu = ([b - a for a, b in zip(x, y)] for x, y in zip(old, new))
    dut._log.info(f"wrong check sum, gap in the numbers, sent again, retrained, bad messages, flits sent, flits received: base die {base}, NPU {npu}")
    # one repeat for every damaged flit, and one more for a training during which flits were on their way: all of them are sent again then
    for k, wrong, again in ((base, 5, 3), (npu, 3, 5)):
        assert [k[i] for i in (CRC, TRAIN, SIDE)] == [wrong, 2, 0] and again <= k[AGAIN] <= again + 2
    assert base[SENT] > 100 and base[CAME] > 100 and die.get("n_refused", 0) == 0 and die.get("n_lost", 0) == 0
    die.quiet_check()


@cocotb.test()
async def test_real_marks(dut):
    """LOCKOUT, CES and the log outlive every reset, also the first one and one before the tables are there; only a loss of the supplies clears them, and then
    completely, also if the first start is cut short (errata R4, 12:47)."""
    die = Die(dut)
    await begin(die)

    async def marks():
        got = [await die.rd(0, a, mmio=1) for a in (LOCKOUT, TMON, NERR, NLINK, TIME)]
        assert all(sc == SC_OK for sc, _ in got)
        return dict(zip(("lockout", "ces", "errors", "links", "time"), (got[0][1], got[1][1] & 1, *(v for _, v in got[2:]))))

    async def damaged(n):
        for _ in range(n):
            await die.inject(0, packet(1, SCRATCH, 5, bad_d=1))
            await Timer(1, "us")

    async def same(old, what):
        """After a reset: nothing is lost."""
        await die.until(lambda: not die.one("s_in_reset"), 5000, "the channel is out of its reset")
        new = await marks()
        dut._log.info(f"{what}: {old} -> {new}")
        assert new["lockout"] == old["lockout"] and new["ces"] == old["ces"], what
        assert new["errors"] >= old["errors"] and new["links"] >= old["links"] and new["time"] >= old["time"], what
        return new
    m = await marks()
    assert m["lockout"] == 0 and m["ces"] == 0 and m["errors"] < 4 and m["links"] < 4 and m["time"] < 1000, m
    await damaged(3)
    assert (await die.wr(0, LOCKOUT, 1, mmio=1))[0] == SC_OK
    old = await marks()
    assert old["lockout"] == 1 and old["links"] >= m["links"] + 3, old
    assert not die.one("ready") and await die.aon(KEPT) == 0, "too late, the tables are there"
    await die.bucr(0, 2)
    assert die.get("s_was_cold", 0) == 1
    old = await same(old, "BUCR 10 before the tables are there")
    await die.until(lambda: die.one("ready"), 2_000_000, "READY")
    dut.tj.value = 200
    await die.until(lambda: die.one("cattrip"), 20_000, "CATTRIP")
    dut.tj.value = 100
    await die.until(lambda: not die.one("cattrip"), 20_000, "cool again")
    old = await marks()
    assert old["ces"] == 1 and old["lockout"] == 1
    await die.bucr(0, 2)
    assert die.get("s_was_cold", 0) == 0
    old = await same(old, "BUCR 10")
    await die.pulse_bd()
    old = await same(old, "RESETBD_n")
    dut.resetsb_n.value = 0
    await die.until(lambda: not die.one("phy_sb_rst_n"), 3000, "RESETSB_n takes effect")
    await die.pins_up()
    await die.volts_up()
    await die.pulse_bd()
    old = await same(old, "RESETSB_n")
    # The supplies go away. The first start afterwards is a whole one, then one that RESETSB_n ends after about `life` ns. hbf_rst cuts a
    # channel off 16 cycles before it resets it, so none lives for less than 85 ns, and that only with the fastest reference clock.
    # RESETBD_n cannot do it: it has to be high for 21 cycles before there is a start at all.
    per, usual, cut = 5, None, 0
    dut.ref_half.value = 1000 * per // 2
    for life in (None, 85, 95, 110, 140):
        assert (await die.wr(0, LOCKOUT, 1, mmio=1))[0] == SC_OK
        assert (await die.wr(0, VOLT_OK, 0))[0] == SC_OK
        await Timer(1, "us")
        dut.vdd_ok.value = 0
        await Timer(2, "us")
        await die.volts_up()
        n = die.get("s_starts", 0)
        await die.pulse_bd()
        if life is None:
            usual = await die.until(lambda: not die.get("s_in_reset", 0), 5000, "the channel is out of its reset", 1)
        else:                                                           # 42 cycles: synchroniser, filter of the pin, cutting off
            await Timer(max(1, round(usual + life - 42 * per)), "ns")
            dut.resetsb_n.value = 0
            await Timer(1, "us")
            await die.pins_up()
            await die.volts_up()
            await die.pulse_bd()
            await die.until(lambda: not die.get("s_in_reset", 0), 5000, "the channel is out of its reset", 1)
        await Timer(500, "ns")
        starts = die.get("s_starts", 0) - n
        cut += starts == 2
        m = await marks()
        dut._log.info(f"supplies away, {starts} starts{f', the first one for about {life} ns' if life else ''}: {m}")
        assert m["lockout"] == 0 and m["ces"] == 0 and m["errors"] < 4 and m["links"] < 4 and m["time"] < 1000, m
    assert cut >= 2, "hardly any start was cut short: this is not what we want to test"
    await die.host_down(0)
    await die.host_up(0)
    await die.link_up(0)
    await die.until(lambda: die.one("ready"), 2_000_000, "READY")
    die.quiet_check()
