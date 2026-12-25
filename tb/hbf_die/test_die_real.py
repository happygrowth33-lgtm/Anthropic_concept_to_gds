"""The die level with the real flash channel (run.py real): start, resets, heat and interrupt through all of the die.

The core dies are the model tb/hbf_boot/nand_full.sv, delivered without data; only the link core is a stand-in. Every line that
is read is compared with what was written; the pages are written in the order in which a flash takes them.
"""
import cocotb
from cocotb.triggers import Timer

from host import BUCC, BUCSTS, CAUSE, DIE, FATAL, KEPT, RUNS, SC_OK, ST_ACTIVE, ST_ERROR, STOPPED, TMON, Die

BUSY, ERASED, SEVERE = 2, 7, 9                                          # AxUSER status, table 12
STAT, IMASK, SCRATCH = 0x350, 0x374, 0x3F8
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
    assert await die.aon(RUNS) == 1 and await die.aon(FATAL) == 0 and await die.aon(DIE) & 1
    assert await die.rd(0, BUCSTS, mmio=1) == (SC_OK, 1) and await die.main_reg(0, 0, BUCSTS) == (0, 1)
    assert (await die.rd(0, STAT, mmio=1))[1] >> 10 & 7 == 1, "a new device"
    st, _ = await die.cmd(0, 0, 0)
    assert st == BUSY, f"a flash command before EN: status {st}"
    # an interrupt: the cause is there first, the mask lets it through
    assert not die.get("h_irq", 0)
    assert (await die.wr(0, IMASK, 1 << 11, mmio=1))[0] == SC_OK                     # ready
    await die.until(lambda: die.get("h_irq", 0), 2000, "interrupt of the start", 10)
    assert await die.rd(0, 0x370, mmio=1) == (SC_OK, 1 << 11)
    assert (await die.main_reg(0, 1, 0x370, 1 << 11))[0] == 0
    await die.until(lambda: not die.get("h_irq", 0), 2000, "the interrupt ends", 10)
    await die.enable(0)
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
    dut._log.info(f"{die.get('n_wr', 0)} pages written, {die.get('n_rd', 0)} reads, {die.get('n_beats', 0)} beats compared")
    die.quiet_check()


@cocotb.test()
async def test_real_resets(dut):
    """Every kind of reset while the real channel holds data: only a power cut without a stop may cost something."""
    die = Die(dut)
    await begin(die)
    await die.until(lambda: die.one("ready"), 2_000_000, "READY")
    await die.enable(0)
    assert die.one("s_was_cold") == 1
    await filled(die, 48)
    for kind in (0, 1, 2):
        starts = die.get("s_starts", 0)
        await die.bucr(0, kind, main=bool(kind & 1))
        assert await die.aon(CAUSE) == 4 + kind and die.get("s_starts", 0) == starts + (kind == 2)
        assert die.one("ready") == (kind != 2) or die.get("s_run", 0), "READY"
        if kind == 2:
            assert await die.aon(KEPT) == 1 and not die.one("s_was_cold"), "the block tables were thrown away"
            await die.until(lambda: die.one("ready"), 400_000, "READY after the reset of the channel")
            await die.enable(0)
        await readable(die, 60)
        await filled(die, 8)
    # the link breaks down under full traffic; the channel gets rid of the commands by itself and tells of it
    assert (await die.wr(0, IMASK, LINKED, mmio=1))[0] == SC_OK
    assert (await die.wr(0, 0x370, 0x7FFF, mmio=1))[0] == SC_OK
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
    # figure 32: EN = 0, wait for the stop, supplies away; everything is there after the next start
    v = (await die.rd(0, BUCC, mmio=1))[1]
    assert (await die.wr(0, BUCC, v & ~1, mmio=1))[0] == SC_OK
    await die.until(lambda: die.get("s_shst", 0) == 2, 2_000_000, "the channel stops")
    await Timer(1, "us")
    assert await die.aon(STOPPED) == 1
    dut.resetbd_n.value = 0
    await Timer(1, "us")
    dut.vdd_ok.value = 0
    await Timer(2, "us")
    await die.volts_up()
    dut.resetbd_n.value = 1
    await die.host_down(0)
    await die.host_up(0)
    await die.link_up(0)
    assert die.one("s_was_cold") == 1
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
    await die.until(lambda: die.get("s_shst", 0) == 2, 2_000_000, "orderly stop because of the heat")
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
