"""Every register of a channel against the table in spec_regs.py, over the four ports and the sideband."""
import cocotb
from cocotb.triggers import ClockCycles

from bench import HEAT, PARAMS, Bench
from ref import ADM

HW = (0x010, 0x018, 0x148, 0x14C, 0x350, 0x354, 0x358, 0x35C, 0x360, 0x364, 0x368, 0x370, 0x380, 0x384, 0x388, 0x38C, 0x390)
VARY = {0x370, 0x380, 0x384, 0x388, 0x38C, 0x390}       # causes, numbers of log entries and time: test_log.py
if HEAT:
    VARY |= {0x010, 0x018, 0x350, 0x354}                # hbf_therm itself says how hot it is, not the test


def hardware(b, **s):
    """The registers that show the state of the hardware, from the levels that drive the design."""
    v = dict(run=1, fatal=0, light=0, severe=0, shutdown=0, shst=0, st_safe=0, st_start=0, st_copy=0, ces=0, st_tj=50, st_share=0xFFFF, st_avg=0,
             st_retired=0, st_bad=0, st_pec_max=0, st_spare_min=4, stop=0, rdwait=0, en=0) | s
    ready = v["run"] and not v["severe"] and not v["shutdown"]          # 9.2: the ready signals are low in severe throttling
    b.ref.hw = {
        0x010: v["shst"] << 2 | v["fatal"] << 1 | int(bool(ready)),
        0x018: v["light"] << 1 | v["ces"],
        0x148: v["st_avg"],
        0x14C: int(v["st_retired"] != 0),
        0x350: v["st_safe"] << 13 | v["st_start"] << 10 | v["shst"] << 8 | v["rdwait"] << 7 | (v["stop"] or v["shutdown"]) << 6 | v["shutdown"] << 5
        | v["severe"] << 4 | v["light"] << 3 | v["fatal"] << 2 | v["en"] << 1 | v["run"],
        0x354: v["st_share"] << 16 | v["st_tj"],
        0x358: v["st_copy"],
        0x35C: 0,
        0x360: v["st_pec_max"],
        0x364: v["st_bad"] << 16 | v["st_retired"],
        0x368: v["st_spare_min"],
    } | dict.fromkeys(VARY)


@cocotb.test()
async def after_reset(dut):
    """Every place below 0x400, main band and sideband, and the first ones behind it."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    for off in range(0, 0x408, 4):
        b.reg_rd(b.rng.randrange(4), off)
        b.sb(0, off)
        b.cmd(b.rng.randrange(4), False, off << 8 | 0x02)
    for off in (1, 2, 3, 5, 0x0FFC, 0x1000, 0xFFFC, 0xFFFFF):
        b.reg_rd(0, off)
        b.sb(0, off)
    await b.idle(100_000)                               # six of them add up all blocks of a zone: 512 with 256 planes
    b.check()
    b.check_side()


@cocotb.test()
async def every_bit(dut):
    """Ones, zeros, every bit alone and random words into every register, read back by the other way."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    regs = [o for o in range(0, 0x400, 4) if o not in (0x370, 0x37C, 0x140)]       # these three do something, see below
    for round_, off in enumerate(b.rng.sample(regs, len(regs))):
        words = [0xFFFFFFFF, 0, 0x55555555, 0xAAAAAAAA] + [1 << i for i in range(32)] + [b.rng.getrandbits(32) for _ in range(12)]
        if off == 0x014:
            words = [w for w in words if w >> 8 != 0x484246]                        # no reset
        side = round_ & 1
        for w in words if off in b.ref.words and b.ref.words[off].mask else words[:4]:
            if off == 0x00C:                                                        # one legal value after the other, and any
                w = b.rng.choice([w, w & 0xF000FF3F | b.rng.choice([0, 7, 9, 0xD]) << 24 | b.rng.choice([1, 2, 4]) << 16
                                  | b.rng.choice([1, 2]) << 6])
            if side:
                b.sb(1, off, w)
                await b.idle()
                b.check_side()
                b.reg_rd(b.rng.randrange(4), off)
            else:
                b.reg_wr(b.rng.randrange(4), off, w)
                await b.idle()
                b.check()
                b.sb(0, off)
            await b.idle()
            en, was = b.ref.val[0x00C] & 1, b.ref.hw[0x350]
            # EN shows in STAT; and once it has been 1, EN = 0 is a stop
            seen = getattr(b, "seen", 0) | en
            b.seen = seen
            hardware(b, en=en, stop=int(seen and not en))
            b.check()
            b.check_side()
    # nothing has reached a neighbour
    for off in range(0, 0x400, 4):
        b.reg_rd(0, off)
    await b.idle()
    b.check()


@cocotb.test()
async def features(dut):
    """Set Feature and Get Feature: the same registers, but refused as a whole if anything is wrong with the value."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    for off in range(0, 0x410, 4):
        w = b.ref.words.get(off)
        for _ in range(6 if w and w.mask else 2):
            v = b.rng.getrandbits(32)
            if w and b.rng.random() < 0.8:
                v &= w.mask
                for hi, lo, good in w.rules:
                    v = v & ~(((1 << hi - lo + 1) - 1) << lo) | b.rng.choice(list(good)) << lo
            if off in (0x014, 0x37C, 0x140, 0x370):
                v = 0 if off != 0x014 else v & 0xFFFFFF
            if off == 0x00C:
                v &= ~1
            high = b.rng.random() < 0.1
            b.cmd(1, True, off << 8 | 0x01, data=v | (b.rng.getrandbits(480) << 32 if high else 0))
            await b.idle()
            b.check()
            b.cmd(2, False, off << 8 | 0x02)
        await b.idle()
        b.check()


@cocotb.test()
async def settings_reach_their_places(dut):
    """Each output that carries a setting shows the bits of its register."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    nets = {    # output: register, high bit, low bit
        "cfg_retry_host": (0x330, 0, 0), "cfg_max_lvl": (0x330, 6, 4), "cfg_cecc_thr": (0x330, 10, 8), "cfg_keep": (0x334, 0, 0),
        "cfg_lost_limit": (0x334, 5, 4), "cfg_rd_limit": (0x338, 19, 0), "cfg_max_units": (0x33C, 7, 0), "cfg_max_prog": (0x33C, 15, 8),
        "cfg_max_erase": (0x33C, 23, 16), "cfg_shut": (0x340, 7, 0), "cfg_step": (0x340, 15, 8), "cfg_prop": (0x340, 23, 16),
        "cfg_period": (0x344, 23, 0), "cfg_gap_min": (0x348, 15, 0), "cfg_gap_max": (0x348, 31, 16), "cfg_tttemp": (0x150, 23, 0),
        "cfg_wls": (0x00C, 7, 6), "en": (0x00C, 0, 0), "lg_interval": (0x054, 31, 16), "lg_kind": (0x378, 10, 0)}
    unit = [1, 10**3, 10**6, 10**9, 60 * 10**9, 3600 * 10**9]           # ns (l. 3272)
    for _ in range(12):
        for off in {r for r, *_ in nets.values()}:
            b.reg_wr(b.rng.randrange(4), off, b.rng.getrandbits(32))
        b.reg_wr(0, 0x100, b.rng.getrandbits(b.rng.choice([4, 12, 24])) << 8 | b.rng.randrange(6))
        b.reg_wr(0, 0x104, b.rng.getrandbits(b.rng.choice([4, 12, 24])) << 8 | b.rng.randrange(6))
        await b.idle()
        b.check()
        await ClockCycles(dut.clk, 80)
        for net, (off, hi, lo) in nets.items():
            got = int(getattr(dut, net).value)
            assert got == b.ref.val[off] >> lo & (1 << hi - lo + 1) - 1, f"{net} = {got:x}, register {off:03x} = {b.ref.val[off]:08x}"
        grade = {4: 0, 2: 1, 1: 2}[b.ref.val[0x00C] >> 16 & 0xFF]
        assert int(dut.lg_grade.value) == grade, "ns per cycle: 1, 2, 4 at speed grade 3, 2, 1"
        t0, t1 = ((x >> 8) * unit[x & 0xFF] for x in (b.ref.val[0x100], b.ref.val[0x104]))
        assert int(dut.cfg_t_collect.value) == min(-(-t0 // (1024 << grade)), 2**32 - 1), "steps of 1,024 cycles, 0: no limit"
        assert int(dut.cfg_batch_wait.value) == min(-(-t1 // (1 << grade)), 65535), "cycles"


@cocotb.test()
async def state_of_the_hardware(dut):
    """Registers that show levels of other blocks."""
    b = Bench(dut)
    await b.start()
    for _ in range(40):
        r = b.rng
        s = dict(run=r.randrange(2), fatal=r.randrange(2), light=r.randrange(2), severe=r.randrange(2), shutdown=r.randrange(2) * (not HEAT),
                 shst=r.randrange(3), st_safe=r.randrange(2), st_start=r.randrange(8), st_copy=r.getrandbits(32), ces=r.randrange(2), st_tj=r.getrandbits(8),
                 st_share=r.getrandbits(16), st_avg=r.getrandbits(32), st_retired=r.choice([0, 1, r.getrandbits(16)]),
                 st_bad=r.getrandbits(16), st_pec_max=r.getrandbits(16), st_spare_min=r.randrange(8))
        b.set(**s)
        await ClockCycles(dut.clk, 5)
        hardware(b, **s)
        for off in HW:
            b.sb(0, off)
            b.sb(1, off, 0xFFFFFFFF if off not in (0x018, 0x370) else 0)    # nothing in them can be written
            if not s["severe"]:                         # else the ready signals of the ports are low
                b.reg_rd(0, off)
                b.reg_wr(1, off, 0xFFFFFFFF if off not in (0x018, 0x370) else 0)
        await b.idle()
        b.check()
        b.check_side()


@cocotb.test()
async def bursts(dut):
    """Beat i of a burst is the register 4 i behind the first one, also across holes and off the end."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    b.pauses()
    for turn in range(16):
        for _ in range(6):
            start = b.rng.choice([b.rng.randrange(0, 0x400, 4), 0x2F0, 0x3E0, 0x3F0, b.rng.randrange(0x400)])
            n = b.rng.choice([1, 2, 7, 16, 256 if b.rng.random() < 0.1 else 32])
            if turn & 1:
                b.reg_rd(b.rng.randrange(4), start, n)
            elif not {start + 4 * i for i in range(n)} & {0x00C, 0x014, 0x370, 0x37C, 0x140}:
                b.reg_wr(0, start, b.rng.getrandbits(32), n)
        await b.idle(200_000)
        b.check()


@cocotb.test()
async def the_same_register_at_the_same_time(dut):
    """Four ports and the sideband write one register over and over; whatever is read is one of the written words, whole."""
    b = Bench(dut)
    await b.start()
    for off in (0x3F8, 0x348, 0x394):
        written = {b.ref.val[off]}
        for i in range(60):
            for p in range(4):
                v = b.rng.getrandbits(32)
                written.add(v)
                b.reg_wr(p, off, v, cid=b.rng.choice([ADM, 1, 2]))
            v = b.rng.getrandbits(32)
            written.add(v)
            b.sb(1, off, v)
            for p in range(4):
                b.reg_rd(p, off, cid=b.rng.choice([ADM, 1]))
            b.sb(0, off)
        await b.idle(100_000)
        for c in b.cmds:
            assert c.beats[0][:2] == (0, 0)
            assert c.wr or c.beats[0][2] in written, f"{c}: {c.beats[0][2]:08x} was never written"
        for a in b.sided:
            assert not a["err"] and (a["wr"] or a["data"] in written)
        last = {b.reg_rd(p, off) for p in range(4)}
        await b.idle()
        assert len({c.beats[0][2] for c in last}) == 1
        b.cmds, b.sided = [], []


@cocotb.test()
async def things_that_happen(dut):
    """Writes that do something: CTRL, TMON.CES, LOCKOUT. Each does its own thing, once."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    b.set(ces=1)
    seen = lambda: [x[1] for x in b.lines["Y"]]
    for off, v, pulse in ((0x37C, 1, "010"), (0x37C, 2, "001"), (0x018, 1, None), (0x018, 0, "100"), (0x37C, 0, None), (0x37C, 3, "011"),
                          (0x140, 0, None), (0x018, 2, "100")):
        for way in range(3):
            b.lines["Y"].clear()
            if way == 0:
                b.reg_wr(0, off, v)
            elif way == 1:
                b.sb(1, off, v)
            else:
                b.cmd(3, True, off << 8 | 1, data=v)
            await b.idle()
            assert seen() == ([pulse] if pulse else []), (hex(off), v, seen())
    assert int(dut.lockout.value) == 0
    b.reg_wr(0, 0x140, 1)
    await b.idle()
    assert int(dut.lockout.value) == 1
    b.reg_wr(0, 0x140, 0)
    await b.idle()
    c = b.reg_rd(0, 0x140)
    await b.idle()
    assert c.beats == [(0, 0, 1)], "LOCKOUT cannot be taken back"
    for run in (1, 0, 0, 1):                            # "shall be retained across all reset conditions", also before the start is over
        await b.reset(run=run)
        a = b.sb(0, 0x140)
        await b.idle()
        assert a["data"] == 1 and int(dut.lockout.value) == 1
        b.sided = []
    await b.reset(cold=True)                            # "until the HBF is powered off"
    c = b.reg_rd(0, 0x140)
    await b.idle()
    assert c.beats == [(0, 0, 0)] and int(dut.lockout.value) == 0


@cocotb.test()
async def always_on(dut):
    """Table 15 through the main band; not through this path for the sideband."""
    b = Bench(dut)
    await b.start()
    for i in range(256):
        b.aon(4 * i, b.rng.getrandbits(32))
    for _ in range(300):
        off = b.rng.choice([b.rng.randrange(0, 0x400, 4), b.rng.randrange(0x410), b.rng.getrandbits(24)])
        if b.rng.random() < 0.5:
            b.reg_rd(2, off, b.rng.choice([1, 1, 5]), mmio=0)
        else:
            b.reg_wr(2, off, b.rng.getrandbits(32), b.rng.choice([1, 1, 5]), mmio=0)
    for off in (0, 4, 0x200, 0x3FC):
        b.sb(0, off, mmio=0)
        b.sb(1, off, 5, mmio=0)
    await b.idle(200_000)
    for a in b.sided:
        assert a["err"] and a["data"] == 0
    n_ok = sum(1 for c in b.cmds for i in range(c.ln + 1) if not ((c.addr >> 8) + 4 * i) % 4 and (c.addr >> 8) + 4 * i < 0x400)
    assert len(b.lines["O"]) == n_ok, "one question per register that exists"
    for c in b.cmds:
        for i, a in enumerate(c.beats if not c.wr else []):
            off = (c.addr >> 8) + 4 * i
            assert (a[0] == 1) == (off % 4 != 0 or off >= 0x400), (c, a)
    b.cmds, b.sided = [], []
    # one after the other: contents
    for _ in range(100):
        off = b.rng.randrange(0, 0x400, 4)
        if b.rng.random() < 0.5:
            b.reg_wr(1, off, b.rng.getrandbits(32), mmio=0)
            await b.idle()
            b.ref.aon.clear()
            b.cmds = []
        for o in {off, b.rng.randrange(0, 0x400, 4)}:
            c = b.reg_rd(0, o, mmio=0)
            await b.idle()
            want = int(b.lines["O"][-1][3], 16)
            assert int(b.lines["O"][-1][2], 16) == o and c.beats == [(0, 0, want)]
            b.cmds = []


@cocotb.test()
async def blocks_and_zones(dut):
    """Table entry of every block and erase cycles of every zone, and just beside them."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    n, z = b.ref.blocks, b.ref.zones
    for k in range(n) if n <= 256 else b.rng.sample(range(n), 200):
        b.reg_rd(k % 4, 0x10000 + 8 * k, 2)
    for off in (0xFFFC, 0x10000 + 8 * n - 4, 0x10000 + 8 * n, 0x3FC, 0x400 + 4 * z - 4, 0x400 + 4 * z, 0x20000, 0xFFFFFC):
        b.reg_rd(0, off)
        b.sb(0, off & 0xFFFFF)
        b.reg_wr(1, off, 0xFFFFFFFF)
    for k in range(z):
        b.reg_rd(k % 4, 0x400 + 4 * k)
        b.sb(0, 0x400 + 4 * k, 0)
        b.sb(0, 0x10000 + 8 * (k * 5 % n) + 4)
    await b.idle(400_000)
    b.check()
    b.check_side()
    b.set(run=0)                                        # the tables are not there
    b.ref.run = False
    hardware(b, run=0)
    for off in (0x400, 0x10000, 0x10004, 0x10000 + 8 * n, 0x00C):
        b.reg_rd(0, off)
        b.sb(0, off)
    await b.idle()
    b.check()
    b.check_side()


@cocotb.test()
async def read_settings_wait(dut):
    """RDCFG and TMR1 reach the read path only when no flash command is under way, and STAT says so."""
    b = Bench(dut)
    await b.start()
    b.reg_wr(0, 0x00C, 0x07040041)
    await b.idle()
    b.set(f_hold=15)
    b.flash(1, 0, 5, n=64)
    b.flash(2, 1, 6, n=64)
    await ClockCycles(dut.clk, 200)
    b.reg_wr(0, 0x330, 0x321)
    b.reg_wr(0, 0x104, 700 << 8)
    c = b.reg_rd(0, 0x330)
    await ClockCycles(dut.clk, 300)
    s = b.reg_rd(0, 0x350)
    await ClockCycles(dut.clk, 100)
    await b.sync()
    now = lambda: [int(getattr(dut, x).value) for x in ("cfg_cecc_thr", "cfg_max_lvl", "cfg_retry_host", "cfg_batch_wait")]
    assert c.beats == [(0, 0, 0x321)] and s.beats[0][2] >> 7 & 1 == 1
    assert now() == [5, 3, 0, 0]
    b.set(f_hold=0)
    await b.idle()
    await ClockCycles(dut.clk, 150)                             # the read path ends, question and answer over the link, 16 calm cycles
    s = b.reg_rd(0, 0x350)
    await b.idle()
    assert now() == [3, 2, 1, 700] and s.beats[0][2] >> 7 & 1 == 0
