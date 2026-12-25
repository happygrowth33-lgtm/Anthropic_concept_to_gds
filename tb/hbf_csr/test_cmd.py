"""Every ADMIN command with every answer it can give, jobs in the background, reset command, stop."""
import os
from collections import Counter
from itertools import product

import cocotb
from cocotb.triggers import ClockCycles

from bench import HEAT, PARAMS, Bench
from ref import ADM
from test_regs import hardware

ALL = (1 << 32) - 1
WLS_HOST, WLS_DIE = 0x0D040080, 0x0D040040


def pairs(*p):
    return sum((a | b << 16) << 32 * i for i, (a, b) in enumerate(p))


async def one(b, *a, limit=20_000, **kv):
    """One command, answered and compared with the reference."""
    c = b.cmd(*a, **kv)
    await b.idle(limit)
    b.check()
    return c.beats


@cocotb.test()
async def unknown(dut):
    """Every opcode on both channels: what is not in table 9 gets 0x3; so do the types 01 and 11, with their own type."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    known = {(0, 0x02), (0, 0x04), (0, 0x09), (0, 0x0A), (0, 0x20), (1, 0x01), (1, 0x03), (1, 0x07), (1, 0x08), (1, 0x20)}
    for wr in (0, 1):
        for op in range(256):
            for user in ((2,) if op > 0x30 else (2, 1, 3)):
                if user != 2 or (wr, op) not in known:
                    b.cmd(op % 4, bool(wr), b.rng.getrandbits(28) << 8 | op, user, b.rng.choice([0, 0, 3]), data=b.rng.getrandbits(512))
    await b.idle(100_000)
    assert all(c.beats[0][:2] == (3, 0) for c in b.cmds)
    b.check()


@cocotb.test()
async def erase(dut):
    """Secure Erase: fields, zones, background, second one, failure, not ready."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    z = b.ref.zones
    done = lambda: [x for x in b.lines["J"]]
    # wrong ones: nothing may start
    for hi, data, kv in ((0b1000, 0, {}), (0b1100, 0, {}), (0b0111, 0, {}), (0b0110, 0, {}), (0b0110, 1 << z, {}), (0b0110, 1 << z | 1, {}),
                         (0b0110, 1 << 32, {}), (0b0100, 1, {}), (0b0101, 1 << 511, {}), (0b0000, 0, {}), (0b0010, 0, {}), (0b0001, 0, {}),
                         (0b10100, 0, {}), (1 << 27 | 0b0100, 0, {}), (0b0100, 0, dict(ln=1)), (0b0100, 0, dict(user=6)),
                         (0b0100, 0, dict(user=0x102))):
        got = await one(b, 0, True, hi << 8 | 3, data=data, **kv)
        assert got[0][0] != 0 or hi & 12 == 0, hi
        assert not done(), f"{hi:b} {data:x} has started something"
    # right ones
    for ct, data, want in ((0, 0, (1 << z) - 1), (1, 0, (1 << z) - 1), (2, 1, 1), (2, 1 << z - 1, 1 << z - 1), (2, 0b101, 0b101)):
        b.lines["J"].clear()
        b.set(er_hold=1)
        assert await one(b, 1, True, (4 | ct) << 8 | 3, data=data) == [(0, 0, 0)]
        assert [(int(x[1]), int(x[4], 16)) for x in done()] == [(1, want)]
        job = (await one_quiet(b, 0x35C))
        assert job >> 31 == 1 and job >> 28 & 3 == 1, "JOB: a Secure Erase runs"
        # the second one is refused at once, other commands go on
        b.ref.erasing = True
        assert await one(b, 1, True, 0x0403, data=0) == [(3, 0, 0)]
        assert await one(b, 2, True, 0x0603, data=1) == [(3, 0, 0)]
        assert await one(b, 1, True, 0x0403 | 0x800) == [(1, 0, 0)], "a wrong field comes first"
        b.set(er_hold=0)
        await over(b)
        b.ref.erasing = False
        job = (await one_quiet(b, 0x35C))
        assert job >> 31 == 0 and job >> 28 & 3 == 2, "JOB: all erased"
    assert len(done()) == 1
    # a block that cannot be erased
    b.set(ad_bad_e=2)
    assert await one(b, 1, True, 0x0403) == [(0, 0, 0)]
    await over(b)
    assert (await one_quiet(b, 0x35C)) >> 28 & 3 == 3
    b.set(ad_bad_e=0)
    # not ready
    b.lines["J"].clear()
    b.set(run=0)
    b.ref.run = False
    assert await one(b, 1, True, 0x0403) == [(4, 2, 0)]
    assert not done()
    b.set(run=1)
    b.ref.run = True
    # the block management does not take the job, then the core dies are stopped: answered, and nothing starts
    b.set(ad_hold=1)
    c = b.cmd(0, True, 0x0403)
    s = b.cmd(1, True, 0x0403)
    await ClockCycles(dut.clk, 300)
    await b.sync()
    assert c.done is None and s.beats == [(3, 0, 0)]
    b.set(run=0)
    await b.idle()
    assert c.beats == [(4, 2, 0)]
    b.set(run=1, ad_hold=0)
    await ClockCycles(dut.clk, 300)
    await b.sync()
    assert not done()
    b.cmds = []


async def one_quiet(b, off):
    """Value of a register that is not in the reference."""
    c = b.reg_rd(3, off)
    await b.idle()
    b.cmds.remove(c)
    assert c.beats[0][:2] == (0, 0)
    return c.beats[0][2]


async def over(b, limit=20_000):
    """Until no job runs."""
    await b.until(lambda: not b.job_runs(), "end of the jobs", limit)
    await ClockCycles(b.clk, 20)


@cocotb.test()
async def erase_and_reset(dut):
    """What became of a Secure Erase can be seen after a reset; after the loss of power there has not been one."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    assert (await one_quiet(b, 0x35C)) >> 28 & 3 == 0
    b.set(d_ad=1000)
    await one(b, 0, True, 0x0403)
    await b.reset()
    assert (await one_quiet(b, 0x35C)) >> 28 == 3, "cut short"
    await b.reset()
    assert (await one_quiet(b, 0x35C)) >> 28 == 3
    b.set(d_ad=1)
    await one(b, 0, True, 0x0403)
    await over(b)
    await b.reset()
    assert (await one_quiet(b, 0x35C)) >> 28 == 2, "complete"
    await b.reset(cold=True)
    assert (await one_quiet(b, 0x35C)) >> 28 == 0


@cocotb.test()
async def remap(dut):
    """Zone Remapping: only with WLS = 10, all 16 pairs are looked at before the first one is exchanged."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    z = b.ref.zones
    swaps = lambda: [(int(x[2]), int(x[3])) for x in b.lines["J"] if x[1] == "0"]
    assert await one(b, 0, True, 0x08, data=pairs((0, 1))) == [(5, 0, 0)], "the base die levels the wear itself"
    b.reg_wr(0, 0x00C, WLS_HOST)
    await b.idle()
    b.check()
    for hi, data, kv in ((1, pairs((0, 1)), {}), (0xFF, pairs((0, 1)), {}), (0, pairs((0, z)), {}), (0, pairs((z, 0)), {}), (0, pairs((0, 1), (1, 2)), {}),
                         (0, pairs((0, 1), (2, 0)), {}), (0, pairs((0, 1), (0, 2)), {}), (0, pairs((0, 1), (2, 1)), {}), (0, pairs((1, 0x8000)), {}),
                         (0, pairs((0, 1), (0, 1)), {}), (0, pairs((0, 1)) | pairs((0, 0x100)) << 480, {}), (1 << 8, pairs((0, 1)), {}),
                         (0, pairs((0, 1)), dict(ln=2)), (0, pairs((0, 1)), dict(user=0xA))):
        got = await one(b, 0, True, hi << 8 | 8, data=data, **kv)
        assert got[0][0] != 0 and not swaps(), f"{hi:x} {data:x}"
    for data, want in ((0, []), (pairs(*[(k, k) for k in range(16)]), []), (pairs(*[(0xFFFF, 0xFFFF)] * 16), []), (pairs((0, 1)), [(0, 1)]),
                       (pairs((2, 3)) << 480, [(2, 3)]), (pairs((3, 1), (7, 7), (0, 2)), [(3, 1), (0, 2)])):
        b.lines["J"].clear()
        assert await one(b, 2, True, 0x08, data=data) == [(0, 0, 0)]
        assert swaps() == want, "the pairs in their order"
    # full size: as many pairs as there are zones for
    ids = b.rng.sample(range(z), z)
    b.lines["J"].clear()
    p = list(zip(ids[::2], ids[1::2]))[:16]
    assert await one(b, 2, True, 0x08, data=pairs(*p)) == [(0, 0, 0)]
    assert swaps() == p
    # the second one of two fails: status 4, info 4, and the rest is not done
    b.lines["J"].clear()
    n = int(dut.sj_n.value)
    b.set(ad_bad_s=1, ad_bad_at=n + 1)
    c = b.cmd(0, True, 0x08, data=pairs((0, 1), (2, 3)))
    await b.idle()
    assert c.beats == [(4, 4, 0)] and swaps() == [(0, 1)]
    b.cmds = []
    # while a Secure Erase runs the exchange goes on; two at a time do not. The second pair waits here until all have asked
    b.set(ad_bad_at=0, d_ad=300, er_hold=1)
    assert await one(b, 0, True, 0x0403) == [(0, 0, 0)]
    b.lines["J"].clear()
    c = b.cmd(0, True, 0x08, data=pairs((0, 1), (2, 3)))
    await b.until(lambda: int(dut.sj_on.value), "the exchange begins", 2_000, 1)
    b.set(ad_hold=1)
    d = b.cmd(1, True, 0x08, data=pairs((0, 1)))
    e = b.cmd(2, True, 0x0403)
    job = b.reg_rd(3, 0x35C)
    await ClockCycles(dut.clk, 400)
    b.set(ad_hold=0)
    await b.idle()
    assert (c.beats, d.beats, e.beats) == ([(0, 0, 0)], [(6, 6, 0)], [(3, 0, 0)]) and job.beats[0][2] >> 30 == 3
    assert swaps() == [(0, 1), (2, 3)]
    # the erase ends, and fails, in the middle of an exchange: that is not the end of the exchange
    b.set(sj_hold=1, ad_bad_e=2)
    c = b.cmd(0, True, 0x08, data=pairs((0, 1), (2, 3)))
    await b.until(lambda: int(dut.sj_on.value), "the exchange begins", 2_000, 1)
    b.set(er_hold=0)
    await b.until(lambda: not int(dut.er_on.value), "end of the erase")
    await ClockCycles(dut.clk, 300)
    await b.sync()
    assert not c.done and len(swaps()) == 3
    b.set(sj_hold=0, ad_bad_e=0)
    await b.idle()
    assert c.beats == [(0, 0, 0)] and len(swaps()) == 4
    await over(b)
    # a Secure Erase while an exchange runs
    b.set(d_ad=1000)
    c = b.cmd(0, True, 0x08, data=pairs((0, 1), (2, 3)))
    await ClockCycles(dut.clk, 100)
    d = b.cmd(1, True, 0x0403)
    await b.idle()
    assert c.beats == [(0, 0, 0)] and d.beats == [(4, 6, 0)]
    b.set(run=0)
    c = b.cmd(0, True, 0x08, data=pairs((0, 1)))
    await b.idle()
    assert c.beats == [(4, 2, 0)]
    b.cmds = []


@cocotb.test()
async def exchange_waits_for_reads(dut):
    """A flash read that waits for its plane while two zones are exchanged would get the data of the other zone, with status 0 (seen in
    the assembled channel by an outside review). So an exchange begins when every older read has its answer, and the younger ones
    wait for its end, good or bad. Writes, ADMIN commands and the sideband go on."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    b.reg_wr(0, 0x00C, WLS_HOST | 1)
    await b.idle()
    b.cmds = []
    page = lambda: b.rng.randrange(1 << 10)
    gone = lambda: [int(x[3], 16) for x in b.lines["a"]]        # addresses of the reads that the cores have got
    for how, bad in product(("answers", "offers", "host", "none"), (0, 1)):
        for x in "JDaw":
            b.lines[x].clear()
        b.set(tr_flash=1, sj_hold=1, ad_bad_s=bad, ad_bad_at=int(dut.sj_n.value) + 1 if bad else 0, d_rest=b.rng.choice([0, 300]))
        # the cores are busy, or do not even take the reads, or keep their data because the host does not take them
        b.set(f_hold=15 * (how == "answers"), p_fa=256 * (how == "offers"), r_stop=15 * (how == "host"))
        # with "offers" one read of each port: the next ones would wait in the route and count as younger ones
        old = [b.flash(p, False, page(), 0, b.rng.randrange(1, 5) if how != "host" else 8, i)
               for i in range(dict(answers=3, offers=1, host=2, none=0)[how]) for p in range(4)]
        await ClockCycles(dut.clk, 100)
        c = b.cmd(1, True, 0x08, data=pairs((0, 1), (2, 3)))
        await ClockCycles(dut.clk, 100)
        young = [b.flash(p, False, page(), 0, 2, 9) for p in range(4)]
        wr = [b.flash(p, True, page(), 0, 2, 9) for p in range(4)]
        side = b.sb(0, 0x300)
        adm = [b.reg_wr(p, 0x3F8, 7) for p in range(4)]
        await ClockCycles(dut.clk, 600)
        await b.sync()
        assert not c.done and not any(x.done for x in young) and side["data"] == 0x42460001
        assert how == "offers" or len(b.lines["w"]) == 4 and all(x.done for x in adm if x.port != 1), "writes do not wait"
        if old:
            assert not b.lines["J"], "begun beside reads that are under way"
            b.set(f_hold=0, p_fa=0, r_stop=0)
            await b.until(lambda: int(dut.sj_on.value), "the exchange begins", 5_000, 1)
            await ClockCycles(dut.clk, 300)
            await b.sync()
        begin = int(b.lines["J"][0][0])
        assert all(x.done and x.done < begin for x in old), f"{how}: begun at {begin}, older reads answered at {[x.done for x in old]}"
        assert len(b.lines["J"]) == 1 and Counter(gone()) == Counter(x.addr for x in old), "reads wait for the end of the exchange"
        b.set(sj_hold=0)
        await b.idle()
        assert c.beats == [((4, 4, 0) if bad else (0, 0, 0))] and len(b.lines["D"]) == 2 - bad
        end = int(b.lines["D"][-1][0])
        assert all(int(x[0]) > end for x in b.lines["a"][len(old):]) and len(b.lines["a"]) == len(old) + 4
        b.check_flash()
        b.check(adm)
        b.cmds = []
    # an older read is never answered: nothing is exchanged, the younger ones go on
    limit = 1 << PARAMS["OLD_LG"]
    b.set(f_hold=1, ad_bad_at=0)
    b.lines["J"].clear()
    old = b.flash(0, False, 5)
    await ClockCycles(dut.clk, 50)
    t = int(dut.cyc.value)
    c = b.cmd(1, True, 0x08, data=pairs((0, 1)))
    await ClockCycles(dut.clk, 150)                             # its way over the link; the other ports know nothing of it before
    young = b.flash(2, False, 6)
    await ClockCycles(dut.clk, limit - 450)
    job = b.reg_rd(3, 0x35C)
    await ClockCycles(dut.clk, 100)
    await b.sync()
    assert not c.done and not young.done and job.beats[0][2] >> 30 & 1
    await ClockCycles(dut.clk, 400)
    await b.sync()
    assert c.beats == [(6, 3, 0)] and limit <= c.done - t < limit + 150 and young.done and not old.done
    # it has to stop while an exchange waits: nothing is exchanged either
    c = b.cmd(1, True, 0x08, data=pairs((0, 1)))
    await ClockCycles(dut.clk, 100)
    b.set(run=0)
    await ClockCycles(dut.clk, 50)
    await b.sync()
    assert c.beats == [(4, 2, 0)]
    b.set(run=1, f_hold=0)
    await b.idle()
    assert old.done and not b.lines["J"]
    # too hot while zones are exchanged: reads are refused, they do not wait
    b.set(sj_hold=1)
    c = b.cmd(1, True, 0x08, data=pairs((0, 1)))
    await b.until(lambda: int(dut.sj_on.value), "the exchange begins", 2_000, 1)
    young = [b.flash(p, False, page()) for p in range(4)]
    await ClockCycles(dut.clk, 50)
    b.set(severe=1)
    await ClockCycles(dut.clk, 50)
    await b.sync()
    assert all(x.beats == [(9, 1, 0)] for x in young) and not c.done
    b.set(severe=0, sj_hold=0)
    await b.idle()
    assert c.beats == [(0, 0, 0)]


@cocotb.test()
async def exchange_after_exchange(dut):
    """Two exchanges in short succession, and reads that wait for the end of the first one: some of them go on in between, and the
    second one waits for them. Also with up to 15 registers in the wires between the units: then the old rd_none = 1 is still
    on its way when the second exchange begins (rule a_rise)."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    b.reg_wr(0, 0x00C, WLS_HOST | 1)
    await b.idle()
    b.cmds = []
    b.set(f_lat=100, d_ad=0, d_rest=0)
    seen, near = Counter(), 0
    for turn in range(200):
        far = b.rng.choice([0, 4, 15, 15, 15])
        await ClockCycles(dut.clk, 40)                  # nothing is under way in these wires
        await b.sync()
        b.lines["G"].clear()
        b.lines["D"].clear()
        b.set(n_way=far)
        c = b.cmd(1, True, 0x08, data=pairs((0, 1)))
        await b.until(lambda: int(dut.rd_hold.value), "the first exchange begins", 400, 1)
        reads, again = far + 5, b.rng.randrange(60)     # rd_hold has arrived: the reads wait at the doors; a command needs some 50 cycles to hbf_csr
        for t in range(max(reads, again) + 1):
            if t == reads:
                for i in range(12):
                    b.flash(i % 4, False, b.rng.randrange(1 << 10), 0, 1, i)
            if t == again:
                d = b.cmd(2, True, 0x08, data=pairs((2, 3)))
            await ClockCycles(dut.clk, 1)
        await b.idle()
        assert c.beats == [(0, 0, 0)]
        seen[d.beats[0]] += 1
        if os.environ.get("NOTES"):
            dut._log.info(f"far {far}: go {b.lines['G']} done {b.lines['D']} {d.beats[0]}")
        if d.beats[0] == (0, 0, 0) and far == 15:       # cycles from the end of the first exchange to the second command
            near += int(b.lines["G"][1][0]) - int(b.lines["D"][0][0]) < 2 * far
        b.check_flash()
        b.cmds = []
    dut._log.info(f"exchange_after_exchange: {dict(seen)}, {near} times the second one came while the old answer was on its way")
    # (6, 6, 0) is decided when a command comes, its data take 50 cycles over the link: the second exchange never begins that early here
    assert set(seen) <= {(0, 0, 0), (6, 6, 0)} and seen[0, 0, 0] > 20 and near == 0, (seen, near)


@cocotb.test()
async def read_behind_a_write_behind_an_exchange(dut):
    """A host that keeps one ID for its ADMIN commands: two zones are exchanged, a register write waits for the end of that, and the
    write of a page stands behind it in the route. A read of this page may not show what was there before (found by an outside review)."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    b.reg_wr(0, 0x00C, WLS_HOST | 1)
    await b.idle()
    b.cmds = []
    b.set(tr_flash=1, sj_hold=1)
    c = b.cmd(0, True, 0x08, data=pairs((0, 1)))
    reg = b.reg_wr(0, 0x3F8, 5)
    w = b.flash(0, True, 6, 0, 64, 7)
    await ClockCycles(dut.clk, 40)
    r = b.flash(0, False, 6, 0, 1, 99)
    await ClockCycles(dut.clk, 600)
    await b.sync()
    assert r.beats == [(0xA, 0, 0)] and not b.lines["a"] and not b.lines["w"] and not c.done and not reg.done
    b.set(sj_hold=0)
    await b.idle()
    again = b.flash(0, False, 6, 0, 1, 99)
    await b.idle()
    assert c.beats == reg.beats == [(0, 0, 0)]
    b.check_flash()
    assert r.refused and not w.refused and not again.refused


@cocotb.test()
async def jobs_of_ctrl(dut):
    """CTRL starts AD_CLEAR and op 3 for the zones in JOBZ; JOB tells what became of it. Both in one write are refused (found by an
    outside review: one was lost and JOB said "done"), what else is in that write is done."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    state = lambda: one_quiet(b, 0x35C)
    assert await state() == 0
    for bit, op in ((4, 2), (8, 3)):
        b.lines["J"].clear()
        zones = b.rng.getrandbits(32)
        b.reg_wr(0, 0x394, zones)
        b.reg_wr(0, 0x37C, bit)
        await b.idle()
        await over(b)
        assert [(int(x[1]), int(x[4], 16)) for x in b.lines["J"]] == [(op, zones)]
        assert (await state()) >> 26 & 3 == 2
        b.lines["J"].clear()
        b.lines["Y"].clear()
        c = b.cmd(0, True, 0x37C01, data=13) if bit == 4 else b.reg_wr(0, 0x37C, 13)     # CLEAR, RELEASE and SNAP
        await b.idle()
        await ClockCycles(dut.clk, 200)
        await b.sync()
        assert c.beats == [(0, 0, 0)] and not b.lines["J"] and [x[1] for x in b.lines["Y"]] == ["010"]
        assert (await state()) >> 26 & 3 == 3
    b.set(sj_hold=1)
    b.reg_wr(0, 0x37C, 4)
    await b.idle()
    await ClockCycles(dut.clk, 50)
    assert (await state()) >> 26 & 3 == 1
    for bits in (8, 12):                                # refused: one is running
        b.reg_wr(0, 0x37C, bits)
        await b.idle()
        assert (await state()) >> 26 & 3 == 3
    b.set(sj_hold=0)
    await over(b)
    assert (await state()) >> 26 & 3 == 3, "the end of the first one says nothing about the others"
    b.set(d_ad=5, ad_bad_s=1, ad_bad_at=int(dut.sj_n.value) + 1)
    b.reg_wr(0, 0x37C, 4)
    await b.idle()
    await over(b)
    assert (await state()) >> 26 & 3 == 3
    b.set(run=0)
    b.lines["J"].clear()
    b.reg_wr(0, 0x37C, 4)
    await b.idle()
    await ClockCycles(dut.clk, 50)
    assert (await state()) >> 26 & 3 == 3 and not b.lines["J"]


@cocotb.test()
async def bist_and_capacity(dut):
    """BIST has no type; Reduced Capacity gives the bitmap, 64 bytes per beat."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    n = max(1, b.ref.blocks // 512)
    for t in (0, 1, 0xFF):
        await one(b, 0, True, t << 8 | 7, ln=b.rng.randrange(3))
    for kind, off, ln, kv in ((0, 0, 0, {}), (0, 0, n - 1, {}), (0, n - 1, 0, {}), (0, 0, n, {}), (0, n, 0, {}), (0, 0xFFFF, 0, {}), (3, 0, 0, {}),
                              (0xFF, 0, 0, {}), (0, 0, 0, dict(user=6)), (0, 1 << 16, 0, {}), (1, n, 0, {}), (2, 0xFFFF, 255, {})):
        await one(b, 1, False, off << 16 | kind << 8 | 0x0A, ln=ln, **kv)
    b.set(run=0)
    b.ref.run = False
    assert await one(b, 1, False, 0x0A) == [(4, 2, 0)]


@cocotb.test()
async def link_counters(dut):
    """Read UCIe Errors: the eight counters of the link, all of the same moment."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    for _ in range(4):
        b.link_counters()
        assert (await one(b, 0, False, 0x09))[0][2]
    await one(b, 0, False, 0x09, ln=1)
    await one(b, 0, False, 0x109)
    await one(b, 0, False, 0x09, user=0x42)


@cocotb.test()
async def log_pages(dut):
    """Get Log Page: page numbers and places that do not exist, empty logs, sizes as in SMSZ, ENC, ESZ and VSTSZ."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    b.ref.log_empty = {1, 2, 3}
    regs = {o: await one_quiet(b, o) for o in (0x050, 0x058, 0x060, 0x064)}
    size = [regs[0x050], (regs[0x060] & 0xFFFF) * (regs[0x064] & 0xFFFF), (regs[0x060] >> 16) * (regs[0x064] >> 16),
            (regs[0x058] >> 8) * (regs[0x058] & 0xFF)]
    assert size == [128, 1024, 512, 1024]
    for page in range(16):
        n = size[page] // 64 if page < 4 else 4
        for off, ln in ((0, 0), (0, n - 1), (n - 1, 0), (0, n), (n, 0), (0xFFFF, 0), (n - 1, 1), (0xFFFF, 255)):
            await one(b, 0, False, off << 16 | page << 8 | 4, ln=ln)
    for hi, user in ((1 << 4, 2), (1 << 24, 2), (0, 6), (0, 0x42)):
        await one(b, 0, False, hi << 8 | 4, user=user)


@cocotb.test()
async def nobody_answers(dut):
    """A part inside that does not answer: 0x4 with info 3 after the time limit, at once from then on, and all is well as soon
    as the late answer has come. Nothing else is held up, and the question that still stands does not change."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    limit = 1 << PARAMS["TMO_LG"]
    for i in range(3):
        b.aon(4 * i, 0x1234 + i)
    pieces = max(1, b.ref.blocks // 512)
    for dead, flag, ask in (("ao_dead", 17, lambda i: b.reg_rd(0, 4 * i, mmio=0)), ("bm_dead", 18, lambda i: b.cmd(0, False, i % pieces << 16 | 0x0A)),
                            ("bq_dead", 18, lambda i: b.reg_rd(0, 0x10008 + 8 * i))):
        b.set(**{dead: 1})
        c = ask(0)
        await ClockCycles(dut.clk, 40)
        other = b.sb(0, 0x3F8)
        await b.idle(3 * limit)
        assert c.beats == [(4, 3, 0)] and other["err"] == 0
        t = int(dut.cyc.value)
        c = ask(1)
        await b.idle()
        assert c.beats == [(4, 3, 0)] and c.done - t < 100
        assert (await one_quiet(b, 0x350)) >> 17 & 7 == 1 << flag - 17
        b.set(**{dead: 0})
        await ClockCycles(dut.clk, 200)
        b.cmds = []
        c = ask(2)
        await b.idle()
        b.check()
        assert c.beats[0][0] == 0 and (await one_quiet(b, 0x350)) >> 17 & 7 == 0
        b.sided = []


@cocotb.test(skip=PARAMS["ASK_LG"] > 12)
async def jobs_that_do_not_end(dut):
    """The block management does not take a job, or does not come to its end: the host gets 0x4 with info 3, nothing is started
    later, and what is still under way holds the place of the next one."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    b.reg_wr(0, 0x00C, WLS_HOST | 1)
    await b.idle()
    b.cmds = []
    ask, runs = 1 << PARAMS["ASK_LG"], 1 << PARAMS["RUN_LG"]
    for op, data in ((0x0403, 0), (0x08, pairs((0, 1)))):
        b.set(ad_hold=1)
        t = int(dut.cyc.value)
        c = b.cmd(0, True, op, data=data)
        await b.idle(3 * ask)
        assert c.beats == [(4, 3, 0)] and ask <= c.done - t < ask + 200
        b.set(ad_hold=0)
        await ClockCycles(dut.clk, 200)
        await b.sync()
        assert not b.lines["J"], "started after it had been given up"
    b.reg_wr(0, 0x37C, 4)
    b.set(ad_hold=1)
    await ClockCycles(dut.clk, ask + 100)
    assert (await one_quiet(b, 0x35C)) >> 26 & 3 == 3
    # the second pair has its own time to be taken, however long the first one took
    b.set(ad_hold=0, d_ad=0, sj_hold=1)
    b.lines["J"].clear()
    c = b.cmd(0, True, 0x08, data=pairs((0, 1), (2, 3)))
    await ClockCycles(dut.clk, ask + 200)
    b.set(ad_hold=1, sj_hold=0)
    await ClockCycles(dut.clk, 100)
    b.set(ad_hold=0)
    await b.idle()
    assert c.beats == [(0, 0, 0)] and len(b.lines["J"]) == 2
    b.lines["J"].clear()
    # an exchange that takes too long goes on; its answer does not wait for it, nor do the reads of other zones
    b.set(ad_hold=0, d_ad=0)
    b.set(sj_hold=1)
    t = int(dut.cyc.value)
    c = b.cmd(0, True, 0x08, data=pairs((0, 1), (2, 3)))
    await b.until(lambda: int(dut.sj_on.value), "the exchange begins", 2_000, 1)
    r = b.flash(2, False, 7)
    await b.idle(3 * runs)
    assert c.beats == [(4, 3, 0)] and runs <= c.done - t < runs + 200 and t + runs < r.done
    d = b.cmd(0, True, 0x08, data=pairs((0, 1)))
    await b.idle()
    assert d.beats == [(6, 6, 0)] and len(b.lines["J"]) == 1
    b.set(sj_hold=0)
    await over(b)
    await ClockCycles(dut.clk, 100)
    await b.sync()
    assert [(int(x[2]), int(x[3])) for x in b.lines["J"]] == [(0, 1), (2, 3)]
    d = b.cmd(0, True, 0x08, data=pairs((0, 1)))
    await b.idle()
    assert d.beats == [(0, 0, 0)]


@cocotb.test()
async def link_lost_during_a_remapping(dut):
    """The flush does not wait for the exchange; it goes on to its end, and holds the place of the next one until then."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    b.reg_wr(0, 0x00C, WLS_HOST)
    await b.idle()
    b.cmds = []
    b.set(sj_hold=1)
    b.cmd(0, True, 0x08, data=pairs((0, 1), (2, 3)))
    await ClockCycles(dut.clk, 200)
    b.set(flush=1, lost=1)
    await ClockCycles(dut.clk, 3)
    await b.sync()
    b.open.clear()
    b.cmds = []
    b.set(flush=0)
    for t in range(200):
        await ClockCycles(dut.clk, 1)
        if not int(dut.flushing.value):
            break
    assert not int(dut.flushing.value), "the flush waits for the exchange"
    b.set(lost=0)
    c = b.cmd(0, True, 0x08, data=pairs((0, 1)))
    await b.idle()
    assert c.beats == [(6, 6, 0)] and (await one_quiet(b, 0x35C)) >> 30 & 1
    b.set(sj_hold=0)
    await over(b)
    await b.sync()
    assert [(int(x[2]), int(x[3])) for x in b.lines["J"]] == [(0, 1), (2, 3)]
    c = b.cmd(0, True, 0x08, data=pairs((0, 1)))
    await b.idle()
    assert c.beats == [(0, 0, 0)]
    # the link is lost while the exchange waits for an older read: it does not begin any more
    b.lines["J"].clear()
    b.reg_wr(0, 0x00C, WLS_HOST | 1)
    await b.idle()
    b.set(f_hold=1)
    b.flash(0, False, 5)
    await ClockCycles(dut.clk, 50)
    b.cmd(1, True, 0x08, data=pairs((0, 1)))
    await ClockCycles(dut.clk, 100)
    b.set(flush=1, lost=1)
    await ClockCycles(dut.clk, 3)
    await b.sync()
    b.open.clear()
    b.cmds = []
    b.set(flush=0)
    await ClockCycles(dut.clk, 100)
    assert int(dut.flushing.value) and not int(dut.rd_hold.value)
    b.set(f_hold=0)
    await b.until(lambda: not int(dut.flushing.value), "end of the flush", 2_000)
    b.set(lost=0)
    r = b.flash(0, False, 6)
    await b.idle()
    assert r.done and not b.lines["J"]
    c = b.cmd(0, True, 0x08, data=pairs((0, 1)))
    await b.idle()
    assert c.beats == [(0, 0, 0)]


@cocotb.test()
async def link_lost_before_a_job_is_taken(dut):
    """The block management does not take the job, and the link is lost. The flush does not wait for it (found by an outside review: for
    up to 2**20 cycles), but the offer stands, and the job is carried out to its end, once: all pairs, or the whole erase."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    b.reg_wr(0, 0x00C, WLS_HOST)
    await b.idle()
    b.cmds = []
    for turn in range(24):
        remap = turn & 1
        b.lines["J"].clear()
        b.set(ad_hold=1, d_ad=b.rng.choice([0, 30]))
        b.cmd(turn >> 1 & 3, True, 0x08 if remap else 0x0403, data=pairs((0, 1), (2, 3)) if remap else 0, cid=b.rng.randrange(4))
        await b.until(lambda: int(dut.ad_valid.value), "the job is offered", 200, 1)
        await ClockCycles(dut.clk, b.rng.randrange(40))
        b.set(flush=1, lost=1)
        await ClockCycles(dut.clk, b.rng.choice([1, 1, 20]))
        b.set(flush=0)
        await ClockCycles(dut.clk, 30)
        assert not int(dut.flushing.value) and int(dut.ad_valid.value), "the flush waits for the job, or the offer is gone"
        await b.sync()
        b.open.clear()
        b.cmds = []
        b.set(lost=0)
        c = b.cmd(1, True, 0x08, data=pairs((0, 1)))
        r = b.reg_rd(2, 0x3F8)
        await b.idle()
        assert c.beats == [(6, 6, 0)] and r.done, c.beats
        job = await one_quiet(b, 0x35C)
        assert (job >> 31, job >> 30 & 1) == (not remap, remap)
        b.set(ad_hold=0)
        await over(b)
        await b.sync()                                  # and no answer comes out: bench.py finds no command for it
        assert [(int(x[2]), int(x[3])) for x in b.lines["J"]] == [(0, 1), (2, 3)] if remap else len(b.lines["J"]) == 1
        assert remap or (await one_quiet(b, 0x35C)) >> 28 & 3 == 2
        b.cmds = []


@cocotb.test()
async def reset_command(dut):
    """BUCR: only with its key; the answer leaves first; every type; more of them while the first is under way."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    edges = lambda: [(int(x[0]), x[1][4], int(x[2])) for x in b.lines["X"]]

    def pulses():
        out, high = [], False
        for t, v, typ in edges():
            if v == "1" and not high:
                out.append([t, None, typ])
            if v == "0" and high:
                out[-1][1] = t
            high = v == "1"
        return out
    gap = PARAMS["RST_GAP"]
    for word in (0, 2, 0x48424600 ^ 0x100, 0x42465500, 0x484246 << 8 | 3, 0xFFFFFFFF):
        b.reg_wr(0, 0x014, word)
        b.sb(1, 0x014, word)
    await b.idle()
    await ClockCycles(dut.clk, 70 * gap)
    await b.sync()
    assert not pulses(), "no reset with a wrong key or type 11"
    assert await one_quiet(b, 0x014) in (0, 2, 3), "the key reads 0"
    for typ in (0, 1, 2):
        for way in (0, 1, 2):
            b.lines["X"].clear()
            word = 0x48424600 | typ
            c = a = None
            if way == 0:
                c = b.reg_wr(3, 0x014, word)
            elif way == 1:
                a = b.sb(1, 0x014, word)
            else:
                c = b.cmd(1, True, 0x1401, data=word)
            await ClockCycles(dut.clk, 60)
            wanted = await one_quiet(b, 0x350)
            assert wanted >> 16 & 1 == 1
            await ClockCycles(dut.clk, 70 * gap)
            await b.sync()
            p = pulses()
            assert len(p) == 1 and p[0][2] == typ and p[0][1] - p[0][0] == 256, p
            t0 = c.done if c else a["done"]
            assert gap * 0.9 <= p[0][0] - t0 <= 3 * gap
            assert (await one_quiet(b, 0x350)) >> 16 & 1 == 0
    # the answer is not taken: the reset waits, but not for ever
    b.lines["X"].clear()
    b.set(b_stop=15)
    b.reg_wr(0, 0x014, 0x48424601)
    await ClockCycles(dut.clk, 8 * gap)
    await b.sync()
    assert not pulses()
    await ClockCycles(dut.clk, 64 * gap)
    await b.sync()
    assert len(pulses()) == 1
    b.set(b_stop=0)
    await b.idle()
    await ClockCycles(dut.clk, 300)
    # two after each other, of different types: both are done
    b.lines["X"].clear()
    b.reg_wr(0, 0x014, 0x48424600)
    await b.idle()
    b.reg_wr(0, 0x014, 0x48424602)
    await b.idle()
    await ClockCycles(dut.clk, 10 * gap + 600)
    await b.sync()
    assert [x[2] for x in pulses()] == [0, 2]
    # up to four while the first one is on its way: of those that wait the one that resets most is carried out, it covers the others
    for types in [(2, 0), (0, 2, 1), (0, 1, 2), (1, 1, 0), (2, 1, 0, 0)] + [[b.rng.randrange(3) for _ in range(b.rng.randrange(2, 5))]
                                                                            for _ in range(8)]:
        b.lines["X"].clear()
        a = [b.sb(1, 0x014, 0x48424600 | typ) for typ in types]
        await b.idle()
        await ClockCycles(dut.clk, 10 * gap + 600)
        await b.sync()
        p = pulses()
        assert a[-1]["done"] < p[0][1], "the last one came too late for this test"
        assert [x[2] for x in p] == [types[0], max(types[1:])], types
    b.cmds = []


@cocotb.test()
async def stop(dut):
    """EN from 1 to 0 is a stop, EN = 0 from the start is not; shutdown is one; EN = 1 again ends it."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    now = lambda: (int(dut.en.value), int(dut.stop_req.value))

    async def en(v):
        c = b.reg_wr(0, 0x00C, 0x0D040040 | v)
        await b.idle()
        await ClockCycles(dut.clk, 3)
        b.cmds.remove(c)
    assert now() == (0, 0)
    await en(0)
    assert now() == (0, 0)
    for _ in range(3):
        await en(1)
        assert now() == (1, 0)
        await en(0)
        assert now() == (0, 1)
    await en(1)
    if not HEAT:                                        # hbf_therm stays in this state until the next reset
        b.set(shutdown=1)
        await ClockCycles(dut.clk, 3)
        assert now() == (1, 1)
        b.set(shutdown=0)
    # on and off as fast as the ports allow
    for i in range(50):
        b.reg_wr(0, 0x00C, 0x0D040040 | i & 1)
    await b.idle()
    await ClockCycles(dut.clk, 3)
    assert now() == (1, 0)
    await b.reset()
    assert now() == (0, 0)


@cocotb.test()
async def random_commands(dut):
    """Random commands on one port, right and wrong, long bursts, pauses everywhere, against the reference in their order."""
    b = Bench(dut)
    await b.start()
    hardware(b)
    b.ref.log_empty = {1, 2, 3}
    b.ref.hw.update(dict.fromkeys((0x35C, 0x350)))
    for i in range(256):
        b.aon(4 * i, b.rng.getrandbits(32))
    r, z = b.rng, b.ref.zones
    b.set(d_ad=0)
    for turn in range(60):
        b.pauses()
        b.link_counters()
        wr = bool(r.randrange(2))                       # reads and writes have no order between them
        for _ in range(12):
            ln = r.choice([0] * 12 + [1, 3, 15, r.randrange(256)])
            user = 2 if r.random() < 0.93 else r.getrandbits(9) & ~3 | r.choice([1, 2, 3])
            top = r.getrandbits(4) << 32 if r.random() < 0.03 else 0
            data, port = 0, 0
            kind = r.randrange(8)
            if kind == 0:
                op = r.getrandbits(8)
                addr = r.getrandbits(28) << 8 | op
                if wr and op in (1, 3, 8, 0x20):
                    continue
            elif kind == 1 and wr:
                off = r.choice([0x3F8, 0x394, 0x150, 0x330, 0x344, r.randrange(0x68), r.randrange(0, 0x400, 4)])
                if off & ~3 in (0x014, 0x37C, 0x370, 0x140):
                    continue
                data = r.getrandbits(32) & r.choice([0xFFFFFFFF, 0x00FFFF7F, 0x7F, 0x7F7F7F])
                addr = off << 8 | 1
            elif kind == 1:
                addr = r.choice([r.randrange(0, 0x400, 4), r.getrandbits(12)]) << 8 | 2
            elif kind == 2 and wr:
                addr = r.choice([0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16]) << 8 | 3
                data = r.choice([0, 1, 1 << z, r.getrandbits(z)])
                if addr >> 8 & 0x1C == 4:
                    continue                            # real ones: test erase
            elif kind == 2:
                addr = r.choice([0, 0, 1, 2, 5]) << 8 | 0x0A | r.choice([0, 0, 1, 700]) << 16
            elif kind == 3 and wr:
                ids = r.sample(range(z), min(z, 6))
                data = pairs(*[r.choice([(x, y), (5, 5), (0, 0)]) for x, y in zip(ids[::2], ids[1::2])])
                if r.random() < 0.2:
                    data |= r.getrandbits(32) << 32 * r.randrange(16)
                addr = r.choice([0, 0, 0, 1]) << 8 | 8
            elif kind == 3:
                addr = r.choice([0, 1, 2, 3, 4, 9]) << 8 | 4 | r.choice([0, 0, 1, 15, 16, 0xFFFF]) << 16
            elif kind == 4 and not wr:
                addr = 0x09
            else:
                off = r.choice([r.randrange(0, 0x400, 4), r.randrange(0, 0x400, 4), 0x400 + 4 * r.randrange(z + 2),
                                0x10000 + 4 * r.randrange(2 * b.ref.blocks + 4), r.getrandbits(24), 0x00C])
                mmio = r.random() < 0.8
                if wr and mmio and {off + 4 * i & ~3 for i in range(ln + 1)} & {0x014, 0x370, 0x37C, 0x140}:
                    continue
                addr, user = off << 8 | 0x20, user & ~4 | mmio << 2
                data = r.getrandbits(32)
                if off == 0x00C and ln == 0:
                    data = r.choice([0x0D040040, 0x0D040080, 0x0D020081, 0x07010040])
            b.cmd(port, wr, addr | top, user, ln, data=data)
        await b.idle(400_000)
        b.check()
