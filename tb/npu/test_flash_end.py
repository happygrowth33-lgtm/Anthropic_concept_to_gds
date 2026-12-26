"""The flash end of a channel strip of the compute die (npu_flash_end) against the real end of the base die, both with their adapters.

What is tested here and nowhere else: the resets of adapter, link and PHY in their order, the registers beside the link (npu_link_csr), the chain
through the strips, and that pages arrive in full through everything together."""
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Lock, ReadOnly, RisingEdge, Timer

CTL, STAT, LOW, HIGH, GO, CNT, EVT = 0x8000, 0x8004, 0x8008, 0x800C, 0x8010, 0x8040, 0x4000
WRITE, MMIO, WIDE = 1 << 31, 1 << 30, 1 << 29
START = dict(cfg_tr=200, cfg_lat=30, cfg_rate=512, cfg_retry_pm=0, cfg_stall_pm=0, cfg_wstall_pm=0, cfg_wire=11, cfg_err=0, cfg_shuffle=1, cfg_cecc_pm=0, cfg_bad_page=0xFFFFFF)


async def start(dut, **kw):
    global chain
    chain = Lock()
    for k, v in {**START, **kw}.items(): getattr(dut, k).value = v
    for k in ("clk", "cmd_valid", "cmd_page", "cmd_groups", "cs_v", "cs", "next_a_v", "next_a", "next_irq", "d_irq", "d_on"): getattr(dut, k).value = 0
    dut.rst_n.value, dut.d_rst_n.value = 1, 7
    await Timer(0.5, "ns")
    dut.rst_n.value, dut.d_rst_n.value = 0, 0           # an edge, not only a level, and before the clock: until then every register holds a random value
    await Timer(1, "ns")
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    await Timer(20, "ns")
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await base(dut, 7)


async def base(dut, resets):
    """Resets of the base die {link, adapter and PHY, sideband} in the order of hbf_rst: cut, resets, connect."""
    dut.d_on.value = 0
    await ticks(dut, 16)
    dut.d_rst_n.value = resets
    await ticks(dut, 64)
    dut.d_on.value = int(resets & 6 == 6)


async def ticks(dut, n):
    for _ in range(n): await RisingEdge(dut.clk)


async def reg(dut, addr, data=None, hop=0, limit=200):
    """One access through the chain, returns what the register held before. Only one at a time is under way."""
    async with chain: return await access(dut, addr, data, hop, limit)


async def access(dut, addr, data, hop, limit):
    dut.cs.value = hop << 49 | (data is not None) << 48 | addr << 32 | (data or 0)
    dut.cs_v.value = 1
    await RisingEdge(dut.clk)
    dut.cs_v.value = 0
    for _ in range(limit):
        await RisingEdge(dut.clk)
        if int(dut.ca_v.value): return int(dut.ca.value)
    assert False, f"no answer for {addr:04x}"


async def side(dut, how, addr, data=0):
    """An access to the base die over the sideband: status, data."""
    if how & WRITE:
        await reg(dut, LOW, data & 0xFFFFFFFF)
        if how & WIDE: await reg(dut, HIGH, data >> 32)
    await reg(dut, GO, how | addr)
    for _ in range(400):
        await ticks(dut, 200)
        s = await reg(dut, STAT)
        if not s >> 5 & 1:
            d = await reg(dut, LOW)
            return s >> 8 & 7, d | (await reg(dut, HIGH)) << 32 if how & WIDE else d
    assert False, "the access does not end"


async def up(dut, limit=60_000):
    for i in range(limit // 200):
        await ticks(dut, 200)
        if await reg(dut, STAT) >> 16 & 1 and int(dut.d_up.value): return 200 * i
    assert False, f"the link does not come up, state {await reg(dut, STAT):x}"


async def pages(dut, groups, first, limit=60_000, bad=0):
    """Every lane reads `groups` pages from `first` on; returns bytes per cycle. bad: lost pages in all."""
    want = int(dut.beats.value) + 256 * groups
    dut.cmd_page.value, dut.cmd_groups.value, dut.cmd_valid.value = first, groups, 1
    while True:
        await RisingEdge(dut.clk)
        if int(dut.cmd_ready.value): break
    dut.cmd_valid.value = 0
    t0 = None
    for _ in range(limit // 10):
        await ticks(dut, 10)
        if t0 is None and int(dut.beats.value) > want - 256 * groups * 3 // 4: t0, b0 = int(dut.cycles.value), int(dut.beats.value)
        if int(dut.beats.value) >= want: break
    t1, b1 = int(dut.cycles.value), int(dut.beats.value)
    await ticks(dut, 300)
    assert int(dut.beats.value) == want, f"{int(dut.beats.value)} of {want} words"
    speed = 64 * (b1 - b0) / (t1 - t0)
    assert int(dut.mismatches.value) == 64 * bad and int(dut.viol.value) == 0      # the data of a lost page are garbage
    lost = [await reg(dut, EVT + 16 * p) & 0xFFFF for p in range(4)]
    assert sum(lost) == bad, f"lost pages {lost}"
    return speed


@cocotb.test()
async def comes_up_and_reads(dut):
    """From reset to pages without a word of software; at full speed."""
    await start(dut)
    t = await up(dut)
    speed = await pages(dut, 100, 0)
    cocotb.log.info(f"up after {t} cycles, {speed:.1f} GB/s")
    assert speed > 192, "slower than the flash"
    n = [await reg(dut, CNT + 4 * k) for k in range(10)]
    assert n[0] > 0 and n[1] > 400 and n[2:4] == [0, 0], f"counters {n}"
    assert await reg(dut, CTL) == 0x107


@cocotb.test()
async def rough_wire(dut):
    """Broken flits, retried pages and pauses everywhere; the counters of the adapter tell of it."""
    await start(dut, cfg_err=(1 << 32) // 100, cfg_retry_pm=50, cfg_stall_pm=100, cfg_wstall_pm=100)
    await up(dut)
    await pages(dut, 40, 77)
    n = [await reg(dut, CNT + 4 * k) for k in range(10)]
    assert n[2] > 0 and n[5] > 0, f"no replay counted: {n}"


@cocotb.test()
async def registers_of_the_base_die(dut):
    """Sideband accesses of all kinds while pages are read, against a copy; the interrupt; the next strip on the chain."""
    await start(dut)
    await up(dut)
    rnd, copy, done = random.Random(1), {}, []
    async def reader():
        for i in range(12): await pages(dut, 20, 500 * i)
        done.append(1)
    cocotb.start_soon(reader())
    for i in range(24):
        space, wide = rnd.choice((0, MMIO)), rnd.choice((0, WIDE))
        a = 0x100 + 4 * rnd.randrange(8) if not wide else 0x100 + 8 * rnd.randrange(4)
        d = rnd.getrandbits(64 if wide else 32)
        s, _ = await side(dut, WRITE | space | wide, a, d)
        assert s == 0, f"write {a:x}: status {s}"
        for k in range(2 if wide else 1): copy[space, a + 4 * k] = d >> 32 * k & 0xFFFFFFFF
    for (space, a), d in copy.items():
        s, r = await side(dut, space, a)
        assert (s, r) == (0, d), f"{space:x} {a:x}: {r:x} instead of {d:x}, status {s}"
    assert not int(dut.irq.value)
    dut.d_irq.value = 1
    await ticks(dut, 6000)
    assert int(dut.irq.value) and await reg(dut, STAT) >> 4 & 1
    await reg(dut, CTL, 0x003)
    await ticks(dut, 5)
    assert not int(dut.irq.value), "switched off"
    await reg(dut, CTL, 0x103)
    dut.d_irq.value = 0
    await ticks(dut, 6000)
    assert not int(dut.irq.value)
    dut.next_irq.value = 1
    await ticks(dut, 3)
    assert int(dut.irq.value), "the interrupt of the next strip"
    # a word for the third strip passes, with one hop less
    async def next_strip():
        while True:
            await RisingEdge(dut.clk)
            if int(dut.next_v.value): break
        assert int(dut.next_d.value) == 1 << 49 | 1 << 48 | 0x0034 << 32 | 0x12345678
        await ticks(dut, 7)
        dut.next_a_v.value, dut.next_a.value = 1, 0xCAFE
        await RisingEdge(dut.clk)
        dut.next_a_v.value = 0
    cocotb.start_soon(next_strip())
    assert await reg(dut, 0x0034, 0x12345678, hop=2) == 0xCAFE
    while not done: await ticks(dut, 100)


@cocotb.test()
async def adapter_alone(dut):
    """Adapter and PHY are reset at both ends while nothing is under way (BUCR type 00): the link sees a Retrain and keeps what it knows."""
    await start(dut)
    await up(dut)
    await pages(dut, 20, 0)
    mark = await reg(dut, 0x0034)
    for i in range(3):
        cocotb.start_soon(base(dut, 5))                 # adapter and PHY of the base die, at any time to ours
        await ticks(dut, 37 * i)
        await reg(dut, CTL, 0x102)
        await ticks(dut, 200)
        assert await reg(dut, CTL) == 0x102, "cut"
        assert await reg(dut, 0x0034) == 0xFFFFFFFF, "a link that is not connected answers with ones"
        s, _ = await side(dut, WRITE | MMIO, 0x104, 0xA5A50000 + i)
        assert s == 0, "the sideband works without the adapter"
        cocotb.start_soon(base(dut, 7))
        await reg(dut, CTL, 0x103)
        await ticks(dut, 100)
        await up(dut)
        assert await reg(dut, 0x0034) == mark
        await pages(dut, 20, 1000 * (i + 1))
        assert (await side(dut, MMIO, 0x104)) == (0, 0xA5A50000 + i)


@cocotb.test()
async def base_die_goes_away(dut):
    """The base die loses its link in the middle of the night: we see it as an error, reset everything, and it goes on."""
    await start(dut)
    await up(dut)
    await pages(dut, 10, 0)
    await base(dut, 1)
    await ticks(dut, 2000)
    s = await reg(dut, STAT)
    assert s >> 17 & 3 and int(dut.irq.value), f"nobody noticed: {s:x}"
    await reg(dut, CTL, 0x100)
    cocotb.start_soon(base(dut, 7))
    await ticks(dut, 100)
    await reg(dut, CTL, 0x103)
    await ticks(dut, 100)
    await up(dut)
    assert not int(dut.irq.value)
    await pages(dut, 20, 3000)


@cocotb.test()
async def lost_page(dut):
    """A page that cannot be corrected and blocks that want a refresh are counted and kept, with an interrupt, also while the link is cut."""
    page, lane = 1234, 2
    await start(dut, cfg_bad_page=page << 2 | lane, cfg_cecc_pm=200)
    await up(dut)
    await pages(dut, 40, 1000)
    n = [await reg(dut, EVT + 16 * p) for p in range(4)]
    assert all(4 <= x <= 14 << 16 and x & 0xFFFF == 0 for x in n) and not int(dut.irq.value), f"{n}"
    for p in range(4): assert 1000 <= await reg(dut, EVT + 16 * p + 8) & 0x3FFFFF < 1040
    assert await reg(dut, EVT + 8) >> 28 == 5
    for i in (1, 2):
        await pages(dut, 40, 1200, bad=i)
        assert int(dut.irq.value)
        assert await reg(dut, EVT + 16 * lane + 4) == 8 << 28 | page
    await reg(dut, CTL, 0x102)
    await ticks(dut, 100)
    assert await reg(dut, EVT + 16 * lane, 0) & 0xFFFF == 2
    await ticks(dut, 5)
    assert not int(dut.irq.value) and await reg(dut, EVT + 16 * lane) == 0
    assert await reg(dut, EVT) >> 16 >= n[0] >> 16, "the other lanes keep theirs"
