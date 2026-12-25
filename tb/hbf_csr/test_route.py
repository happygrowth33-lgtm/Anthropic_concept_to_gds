"""hbf_route with hbf_csr behind it: flash commands and all others mixed on the four ports. bench.py checks for every answer
that it belongs to the oldest open command with its port, direction and ID, and that bursts are not broken up."""
import cocotb
from cocotb.triggers import ClockCycles

from bench import PARAMS, Bench
from ref import ADM

ON, OFF = 0x0D040041, 0x0D040040


async def ready(dut, **kv):
    """Reset, and flash commands go to the cores."""
    b = Bench(dut)
    await b.start(**kv)
    await enable(b, 1)
    return b


async def enable(b, v, bucc=OFF):
    c = b.sb(1, 0x00C, bucc | v)
    while int(b.dut.en.value) != v:
        await ClockCycles(b.clk, 1)
    return c


def any_page(b, few=False):
    return b.rng.randrange(4) if few else b.rng.randrange(1 << b.pl + b.lb + b.bk)


def flash(b, port=None, few=False, ids=(0, 1, 2, 77, ADM)):
    """A random flash command. few: only a few pages, so that reads meet writes."""
    r = b.rng
    n = r.choice([1, 1, 2, 5, 64])
    first = r.randrange(64 - n + 1)
    return b.flash(r.randrange(4) if port is None else port, bool(r.randrange(2)), any_page(b, few), first, n, r.choice(ids),
                   r.getrandbits(7) << 2)


# registers that nobody changes in here, and how many follow them
CONST = {0x000: 3, 0x004: 2, 0x01C: 12, 0x050: 2, 0x300: 12, 0x304: 11, 0x310: 8, 0x3F0: 4, 0x2F0: 12, 0x3F8: 2}


def other(b, port=None, ids=(0, 1, 2, 77, ADM), regs=CONST):
    """A random command for hbf_csr whose answer does not depend on when it is carried out."""
    r = b.rng
    p, cid = r.randrange(4) if port is None else port, r.choice(ids)
    kind = r.randrange(6)
    if kind == 0:
        return b.cmd(p, bool(r.randrange(2)), r.getrandbits(36), r.choice([1, 3]) | r.getrandbits(7) << 2, r.choice([0, 0, 2, 9]), cid,
                     r.getrandbits(512))
    if kind == 1:
        return b.reg_wr(p, 0x100 + 4 * r.randrange(2, 14), r.getrandbits(32), r.choice([1, 1, 3]), cid=cid)     # reads as 0
    if kind == 2:
        return b.cmd(p, True, r.getrandbits(8) << 8 | 7, 2, r.choice([0, 0, 5]), cid, r.getrandbits(512))
    if kind == 3:
        return b.cmd(p, False, r.choice(list(regs)) << 8 | 2, 2, 0, cid)
    off = r.choice(list(regs))
    return b.reg_rd(p, off, r.choice([1, 1, 2, regs[off]]), cid=cid)


@cocotb.test()
async def flash_alone(dut):
    """All arrive at the cores as they were given, in the order of the port, and the answers go back."""
    b = await ready(dut)
    b.set(tr_flash=1)
    for turn in range(12):
        b.pauses()
        b.set(f_lat=b.rng.choice([0, 40, 400]))
        for _ in range(60):
            flash(b)
        await b.idle(200_000)
        b.check_flash()
        for letter, wr in (("a", False), ("w", True)):
            for p in range(4):
                got = [(int(x[2], 16), int(x[3], 16), int(x[4]), int(x[5], 16)) for x in b.lines[letter] if int(x[1]) == p]
                assert got == [(c.id, c.addr, c.ln, c.user) for c in b.cmds if c.wr == wr and c.port == p]
            b.lines[letter].clear()
        b.cmds = []


@cocotb.test()
async def mixed(dut):
    """Everything on every port with few IDs, so that most commands meet one with their ID."""
    b = await ready(dut)
    for turn in range(40):
        b.pauses()
        b.set(f_lat=b.rng.choice([0, 40, 300]), r_stop=0, b_stop=0)
        share = b.rng.choice([0.1, 0.5, 0.9])
        for _ in range(80):
            flash(b) if b.rng.random() > share else other(b)
        await b.idle(400_000)
        b.check_flash()
        b.check()


@cocotb.test()
async def slow_flash_and_equal_ids(dut):
    """Flash and ADMIN with one ID, both ways round, while the cores need 5 us; another ID is not held up."""
    b = await ready(dut)
    for cid in (3, ADM):
        for wr in (False, True):
            b.set(f_hold=1)
            t0 = int(dut.cyc.value)
            f = b.flash(0, wr, 9, 0, 4, cid)
            a = b.reg_wr(0, 0x3F8, 1, cid=cid) if wr else b.reg_rd(0, 0x300, 2, cid=cid)
            g = b.flash(0, wr, 9, 4, 4, cid)
            await ClockCycles(dut.clk, 5000)
            await b.sync()
            assert not f.beats and not a.beats and not g.beats, "an answer before its turn"
            other_id = b.reg_rd(1, 0x300, cid=cid)
            await ClockCycles(dut.clk, 100)
            await b.sync()
            assert other_id.done, "the other ports have nothing to do with it"
            b.set(f_hold=0)
            await b.idle()
            assert f.done < a.done < g.done
            # ADMIN first
            a = b.reg_wr(0, 0x3F8, 1, 3, cid=cid) if wr else b.reg_rd(0, 0x300, 9, cid=cid)
            f = b.flash(0, wr, 9, 0, 4, cid)
            a2 = b.reg_wr(0, 0x3F8, 1, cid=cid) if wr else b.reg_rd(0, 0x304, cid=cid)
            await b.idle()
            assert a.done < f.done < a2.done
    b.check_flash()


@cocotb.test()
async def admin_passes_slow_flash(dut):
    """Flash commands that are never answered on every port, hundreds of them; ADMIN commands with their own ID still get their
    answers in a time that does not depend on it. A new ID, too, as long as it differs in one bit from all under way."""
    b = await ready(dut)
    b.set(f_hold=15)
    n = min(200, (1 << PARAMS["CNT_W"]) - 2)
    for i in range(n):
        for p in range(4):
            b.flash(p, False, i, 0, 64, i & 63)
            b.flash(p, True, i, i & 63, 1, i & 63)
    while b.push_q:
        await ClockCycles(dut.clk, 100)
    await ClockCycles(dut.clk, 5 * n + 400)
    slowest = 0
    for i in range(40):
        for cid in (ADM, 64 + i):
            for p in range(4):
                t0 = int(dut.cyc.value)
                for c in (b.reg_rd(p, 0x300, cid=cid), b.reg_wr(p, 0x3F8, 5, cid=cid)):
                    c.t0 = t0
        await ClockCycles(dut.clk, 700)
        await b.sync()
        for c in b.cmds[-16:]:
            assert c.done, f"{c} held up by flash commands with other IDs"
            slowest = max(slowest, c.done - c.t0)
    assert slowest < 700
    dut._log.info(f"slowest of 16 ADMIN commands asked for at a time: {slowest} cycles")
    b.set(f_hold=0, f_lat=5)
    await b.idle(200_000)
    b.check_flash()
    b.check()


@cocotb.test()
async def nobody_takes_the_answers(dut):
    """A port that takes no answers stops itself only."""
    b = await ready(dut)
    for kind in range(3):
        b.set(r_stop=1, b_stop=1)
        for i in range(30):
            if kind != 1:
                b.reg_rd(0, 0x300, 16, cid=i & 3)
                b.reg_wr(0, 0x3F8, i, 4, cid=i & 3)
            if kind != 0:
                b.flash(0, False, i, 0, 8, 7)
                b.flash(0, True, i, 0, 8, 7)
        await ClockCycles(dut.clk, 600)
        for i in range(30):
            for p in (1, 2, 3):
                b.reg_rd(p, 0x300, cid=ADM)
                b.reg_wr(p, 0x3F8, 5, cid=ADM)
                b.flash(p, bool(i & 1), i, 0, 4, 1)
            b.sb(0, 0x304)
        rest = [c for c in b.cmds if c.port]
        for _ in range(60):
            await ClockCycles(dut.clk, 200)
            await b.sync()
            if all(c.done for c in rest) and not b.side:
                break
        assert all(c.done for c in rest) and not b.side
        assert not any(c.done for c in b.cmds if not c.port)
        b.set(r_stop=0, b_stop=0)
        await b.idle(100_000)
        b.check_flash()
        b.check([c for c in b.cmds if not c.wr])
        b.cmds = []


@cocotb.test()
async def read_after_write(dut):
    """A read does not overtake a write to its page that came in before it at the same port, for 2**WAIT_LG cycles."""
    b = await ready(dut)
    b.set(tr_flash=1)
    met = waited = 0
    for turn in range(30):
        b.pauses()
        if turn % 3 == 0:                               # writes stand in the route for long
            b.set(p_fa=240, p_ar=0, p_aw=0)
        for _ in range(60):
            b.flash(0, bool(b.rng.randrange(2)), b.rng.randrange(3), b.rng.randrange(64), 1, b.rng.randrange(3))
        await b.idle(200_000)
        b.check_flash()
        came = [(int(x[0]), x[1] == "1", int(x[4], 16)) for x in b.lines["H"]]
        went = {w: [int(x[0]) for x in b.lines["w" if w else "a"]] for w in (False, True)}
        n = {False: 0, True: 0}
        writes = []                                     # (page, cycle in which it went on)
        for t, wr, addr in came:
            out = went[wr][n[wr]]
            n[wr] += 1
            if wr:
                writes.append((addr >> 12, t, out))
                continue
            for page, t_in, t_out in writes[-8:]:
                if page == addr >> 12 and t_in < t and t_out > t:
                    met += 1
                    waited += out > t_out
                    assert out >= t_out or out - t >= 1 << PARAMS["WAIT_LG"], f"read at {t}, on its way at {out}, write {t_in} to {t_out}"
        for x in "Haw":
            b.lines[x].clear()
        b.cmds = []
    assert met > 50 and waited > 20
    dut._log.info(f"{met} reads met an older write to their page, {waited} waited for it")


@cocotb.test()
async def read_does_not_wait_for_ever(dut):
    """The write cannot go on (a Secure Erase with its ID stands before it and is not taken): the read goes after 2**WAIT_LG cycles."""
    b = await ready(dut)
    b.set(ad_hold=1)
    e = b.cmd(0, True, 0x0403, cid=5)
    w = b.flash(0, True, 6, 0, 1, 5)
    await ClockCycles(dut.clk, 30)
    r = b.flash(0, False, 6, 1, 1, 6)
    await ClockCycles(dut.clk, 2 * (1 << PARAMS["WAIT_LG"]) + 200)
    await b.sync()
    assert r.done and not w.done and not e.done
    b.set(ad_hold=0)
    await b.idle()
    b.check_flash()


@cocotb.test()
async def not_ready(dut):
    """Every reason not to serve flash commands has its code; ADMIN commands go on."""
    b = Bench(dut)
    await b.start()
    for en, run, shst, fatal, info in ((0, 1, 0, 0, 1), (1, 0, 0, 0, 2), (0, 0, 0, 0, 2), (1, 0, 1, 0, 3), (0, 0, 2, 0, 3), (1, 0, 0, 1, 4),
                                       (0, 1, 1, 0, 1), (0, 0, 2, 1, 4)):
        await enable(b, en)
        b.set(run=run, shst=shst, fatal=fatal)
        b.pauses()
        await ClockCycles(dut.clk, 5)
        for _ in range(40):
            c = flash(b) if b.rng.random() < 0.7 else other(b)
        await b.idle(100_000)
        b.check_flash(refused={(2, 0xD, info)})
        assert all(c.refused for c in b.cmds if c.flash)
        b.check()
    assert int(dut.f_open.value) == 0


@cocotb.test()
async def on_and_off(dut):
    """EN, run and the severe state change at any time under traffic: every command gets one answer, from the cores or a refusal,
    and nothing reaches the cores while flash is off."""
    b = await ready(dut)
    b.set(tr_flash=1)
    codes = {(2, 0xD, 1), (2, 0xD, 2), (9, 9, 1)}
    took = refused = 0
    for turn in range(60):
        b.pauses(120)
        for _ in range(b.rng.randrange(40)):
            flash(b) if b.rng.random() < 0.7 else other(b)
        await ClockCycles(dut.clk, b.rng.randrange(300))
        what = b.rng.randrange(4)
        if what == 0:
            b.sb(1, 0x00C, b.rng.choice([ON, OFF]))
        elif what == 1:
            b.set(run=b.rng.randrange(2))
        elif what == 2:
            b.set(severe=1)
            await ClockCycles(dut.clk, b.rng.randrange(40))
            b.set(severe=0)
    b.set(run=1)
    await b.idle(200_000)
    await enable(b, 1)
    b.check_flash(refused=codes)
    b.check()
    took = sum(not c.refused for c in b.cmds if c.flash) if b.cmds else 0


@cocotb.test()
async def severe(dut):
    """Severe throttling: every command that was taken gets its answer, what comes then 0x9, and in the end all ready signals of the
    ports are low. The sideband works all the time."""
    b = await ready(dut)
    b.set(tr_flash=1)
    refused = served = early = 0
    for turn in range(16):
        b.pauses(100)
        b.set(f_lat=b.rng.choice([20, 500]))
        for _ in range(b.rng.choice([40, 150])):
            flash(b) if b.rng.random() < 0.8 else other(b)
        await ClockCycles(dut.clk, b.rng.randrange(400))
        b.set(severe=1)
        while int(dut.ar_ready.value) or int(dut.aw_ready.value) or int(dut.f_open.value):
            await ClockCycles(dut.clk, 50)
        await ClockCycles(dut.clk, 20_000)              # the last data come in
        assert int(dut.ar_ready.value) == 0 and int(dut.aw_ready.value) == 0
        await b.sync()
        assert len(b.lines["H"]) == sum(c.done is not None for c in b.cmds), "taken, but not answered"
        early += len(b.lines["H"]) < len(b.cmds)
        c = [b.reg_rd(p, 0x300) for p in range(4)] + [b.reg_wr(p, 0x3F8, 1) for p in range(4)]
        a = b.sb(0, 0x300)
        await ClockCycles(dut.clk, 300)
        await b.sync()
        assert not any(x.done for x in c) and a["data"] == 0x42460001
        b.set(severe=0)
        await b.idle(100_000)
        b.check_flash(refused={(9, 9, 1)})
        refused += sum(c.refused for c in b.cmds if c.flash)
        served += sum(not c.refused for c in b.cmds if c.flash)
        b.check()
        b.lines["H"].clear()
    assert refused > 20 and served > 100 and early > 1, (refused, served, early)


@cocotb.test()
async def link_lost(dut):
    """flush at any time under full traffic: all that is under way is drained, not one answer comes out, and after it every
    counter is back at zero: the channel works as before."""
    b = await ready(dut)
    longest = 0
    for turn in range(80):
        b.pauses()
        b.set(f_lat=b.rng.choice([0, 40, 300]), r_stop=b.rng.choice([0, 0, 15]), b_stop=b.rng.choice([0, 0, 15]))
        for _ in range(b.rng.randrange(1, 90)):
            flash(b) if b.rng.random() < 0.6 else other(b)
        await ClockCycles(dut.clk, b.rng.randrange(500))
        b.push_q.clear()
        await ClockCycles(dut.clk, 3)
        b.set(flush=1, lost=1)                          # the host has forgotten everything
        await ClockCycles(dut.clk, 1)
        await b.sync()
        b.lines["X"].clear()
        b.open.clear()
        b.burst = [None] * 4
        b.cmds = []
        for i in range(b.rng.choice([1, 1, 30])):
            await ClockCycles(dut.clk, 1)
        b.set(flush=0)
        t0 = int(dut.cyc.value)
        await ClockCycles(dut.clk, 2)
        for _ in range(400):
            assert int(dut.r_valid.value) == 0 and int(dut.b_valid.value) == 0
            if not int(dut.flushing.value):
                break
            await ClockCycles(dut.clk, 20)
        assert not int(dut.flushing.value), "the flush does not end"
        longest = max(longest, int(dut.cyc.value) - t0)
        assert int(dut.f_open.value) == 0 and int(dut.fl_idle.value) == 1
        b.set(lost=0, r_stop=0, b_stop=0)
        for _ in range(20):
            flash(b) if b.rng.random() < 0.6 else other(b)
        await b.idle(200_000)
        b.check_flash()
        b.check()
    dut._log.info(f"longest flush: {longest} cycles")


@cocotb.test()
async def commands_during_a_flush(dut):
    """ADMIN writes that are drained do nothing: their data may be missing."""
    b = await ready(dut)
    for turn in range(40):
        b.reg_wr(1, 0x3F8, 0x1111 + turn)
        await b.idle()
        b.set(p_w=250)                                  # commands without their data
        for i in range(6):
            b.reg_wr(1, 0x3F8, 0xBAD0000 + i, 4, cid=i)
            b.cmd(2, True, 0x0403, cid=i)
        await ClockCycles(dut.clk, b.rng.randrange(20, 60))
        seen = b.reg_rd(0, 0x3F8)
        await ClockCycles(dut.clk, 60)
        b.push_q.clear()
        b.set(flush=1, lost=1)
        await ClockCycles(dut.clk, 2)
        await b.sync()
        b.open.clear()
        b.cmds = []
        b.set(flush=0)
        while int(dut.flushing.value):
            await ClockCycles(dut.clk, 10)
        b.set(lost=0, p_w=0)
        c = b.reg_rd(0, 0x3F8)
        await b.idle()
        v = c.beats[0][2]
        # values the host has really sent; made-up data would show here
        assert v == 0x1111 + turn or any(v == (0xBAD0000 + i + k * 0x11111111) & 0xFFFFFFFF for i in range(6) for k in range(4)), hex(v)
        b.set(d_ad=1)
        while int(dut.er_on.value) or int(dut.ad_valid.value):
            await ClockCycles(dut.clk, 20)
        await b.sync()
        b.cmds = []


@cocotb.test()
async def settings_under_traffic(dut):
    """Settings of the read path are written again and again between flash commands. That they stand still while one is under way
    is an assertion of the bench (a_steady); here: the last ones arrive."""
    b = await ready(dut)
    for turn in range(60):
        b.pauses()
        b.set(f_lat=b.rng.choice([0, 0, 40]))
        for _ in range(12):
            b.flash(b.rng.randrange(4), bool(b.rng.randrange(2)), any_page(b), 0, b.rng.choice([1, 1, 4]), b.rng.randrange(4))
            v = b.rng.choice([0x000, 0x111, 0x231, 0x720, 0x530])
            b.sb(1, 0x330, v)
            await ClockCycles(dut.clk, b.rng.randrange(60))
        await b.idle()
        await ClockCycles(dut.clk, 5)
        assert (int(dut.cfg_cecc_thr.value), int(dut.cfg_max_lvl.value), int(dut.cfg_retry_host.value)) == (v >> 8 & 7, v >> 4 & 7, v & 1)
        b.check_flash()
        b.cmds = []


@cocotb.test()
async def rate(dut):
    """64 bytes per cycle and port in both directions at the same time, with an ADMIN command between them now and then."""
    b = await ready(dut)
    b.set(f_lat=0)
    n = 60
    for i in range(n):
        for p in range(4):
            b.flash(p, False, i, 0, 64, 1)
            b.flash(p, True, i, 0, 64, 1)
            if i % 20 == 10:
                b.reg_rd(p, 0x300)
                b.reg_wr(p, 0x3F8, 1)
    await b.idle(200_000)
    b.check_flash()
    for p in range(4):
        for wr in (False, True):
            t = sorted(c.done for c in b.cmds if c.port == p and c.wr == wr and c.flash)
            share = 64 * (len(t) - 1 - 10) / (t[-1] - t[10])
            dut._log.info(f"port {p} {'writes' if wr else 'reads '}: {share:.3f} beats per cycle")
            assert share > 0.99 if not wr else share > 0.97
