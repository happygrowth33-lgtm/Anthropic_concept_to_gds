"""Two die-to-die adapters against each other through a behavioural PHY that damages, loses and doubles flits.

The bench compares every flit at the FDIs (exactly once, in order, all 250 bytes). Where a run is written to
files, adapter_ref.check_run also checks every flit on the RDI: CRC, header, number, acknowledgement, window,
begin of repeats, and predicts flit by flit what the receivers show and cancel.
"""
import itertools

import adapter_ref as ref
import numpy as np
from adapter_lib import (ACTIVE, ANY, CAP, DISABLED, E_CAP, E_PART, E_PHY, E_PROT, E_RETRY, E_TIME, FLIP, GONE, HOLE, JUNK, L1, L2, LIE,
                         LINKERROR, LINKRESET, LOSE, MARK, NAK, ONLY, OWN, PAIR, PMNAK, REQ, RESET, RETRAIN, RSP, SLOTS, TWICE, WORK,
                         ZERO, dice, share, test, write_plan, write_sb_plan)


async def logged(link, n, limit=200000, steady=True, **cfg):
    """n flits each way from bring-up on with files; check them; returns what the reference counted.
    steady: no Retrain may take place; False: any may; None: it may, and if none does, the strict rules hold"""
    link.set(log=1)
    await link.up()
    link.push(n, **cfg)
    await link.drain(limit)
    counters = await link.quiet()
    await link.stop_log()
    trained = int(link.dut.n_trains.value) > 0
    assert not (steady and trained), "a Retrain without need"
    steady = not trained if steady is None else steady
    res = ref.check_run(WORK, SLOTS, steady=steady, trdy=int(link.dut.cfg_trdy_pm.value) == 0)
    for c, r in zip(counters, res):
        assert c["tx"] == r["tx"] and c["rx"] == r["rx"], (c, r)
        if steady:                                  # a stall drops flits that were counted when they left
            assert c["nops"] == r["nops"] and c["repeated"] == r["repeated"] and c["crc"] == r["crc"], (c, r)
    return res, counters


@test
async def reference(link):
    """the reference itself: CRC against a division bit by bit, single bytes, header positions, sideband parity"""
    rng = np.random.default_rng(3)
    for n in (0, 1, 77, 255):
        body = rng.integers(0, 256, 126, np.uint8)
        bits = [int(body[i // 8]) >> i % 8 & 1 for i in range(1008)] + [n >> b & 1 for b in range(8)] + [0] * 8
        reg = 0                                     # bits 126*8.. are bytes 126 and 127: the number and zero
        for b in reversed(bits):                    # highest power first
            top = reg >> 15 & 1
            reg = (reg << 1 & 0xFFFF) ^ (0x8005 if top ^ b else 0)
        assert reg == ref.crc(body, n)
        half = np.r_[body, np.uint8(reg & 255), np.uint8(reg >> 8)]
        assert ref.NUMBER[int(ref.remainders(np.tile(half, 2))[0, 0])] == n
    f = ref.Flit(bytes([0xC5, 0x4A]) + bytes(254))
    assert (f.pid, f.kind, f.s, f.nop) == (3, ref.ACK, 0x5A, False)
    assert ref.steps(1, 255) == 1 and ref.after(255) == 1 and ref.steps(3, 254) == 4 and ref.number_of(255) == 1


@test
async def crc_strength(link):
    """which damage the CRC finds for certain, counted with the reference: 1 to 3 bits of a half, whatever one lane
    does during a flit, up to 8 neighbouring lanes in one unit interval"""
    one = [ref.mod(1 << (16 + k)) for k in range(1008)] + [1 << k for k in range(16)]      # remainder of each single bit
    assert 0 not in one and len(set(one)) == 1024
    x = np.array(one)
    pairs = (x[:, None] ^ x[None, :])[np.triu_indices(1024, 1)]
    assert not np.isin(pairs, x).any()
    assert not set(one) & set(ref.NUMBER)           # the same bit wrong in both halves: not taken for another flit

    def hidden(bits):
        """number of patterns on these bits of a flit (without the empty one) that leave both halves without a remainder"""
        free = 0
        for h in (0, 1):
            rows = []
            for c in (one[b % 1024] for b in bits if b // 1024 == h):
                for r in rows:
                    c = min(c, c ^ r)
                rows += [c] * (c != 0)
                free += c == 0
        return (1 << free) - 1
    bit = lambda lane, ui: ((ui // 8) * 64 + lane) * 8 + ui % 8
    assert all(hidden([bit(l, u) for u in range(32)]) == 0 for l in range(64))
    assert all(hidden([bit(l + m, u) for m in range(8)]) == 0 for l in range(57) for u in range(32))
    assert max(hidden([bit(l + m, u + v) for m in range(2) for v in range(8)]) for l in range(63) for u in range(25)) == 1     # of 65535
    assert hidden([bit(l, 5) for l in range(64)]) == (1 << 48) - 1                      # all lanes at once: 2**-16 escape


@test
async def bring_up(link):
    """both ways of starting, fast and slow partners, short and long wires; the messages on the sideband"""
    rng = dice(5)
    for sb_lat, slow in itertools.product((1, 7, 100, 700), (0, 3, 60, 255)):
        cfg = dict(cfg_lat=rng.choice([1, 2, 8, 30]), cfg_sb_lat=sb_lat, cfg_skew=rng.choice([0, 1, 7, 200]), cfg_slow=slow,
                   start=rng.choice([3, 1, 2, 0]))
        await link.reset(**cfg)
        res, c = await logged(link, 150, limit=30000)
        assert [x["repeated"] for x in res] == [0, 0], (cfg, res)
        for s in range(2):
            sent = messages(s)
            names = [m[0] for m in sent]
            assert names[:2] == ["own", "cap"] and sorted(set(names)) == ["cap", "own", "req", "rsp"], names
            assert dict(sent)["cap"] == 1 << 4 | 1 << 5 | 1 << 7 | 1 << 27
    await link.reset(start=0, cfg_lat=8)                    # nobody has anything to send: the link comes up all the same
    await link.up()


REFUSALS = "no power state", "no parity test"               # names of the answers to foreign wishes


def messages(s):
    """names of what adapter s has sent over the sideband while the files were open"""
    words = np.fromfile(f"{WORK}/sb{s}.bin", np.uint32).reshape(-1, 2)[:, 1]
    return [ref.message(h, d) for h, d in ref.packets(words)]


@test
async def slow_partner(link):
    """a protocol layer that takes longer to answer than the time limit of the link: the other side is told to wait, does
    so, and the link comes up later; after the reset and in a Retrain"""
    for s in range(2):
        await link.reset(p_hold=1 << s)
        link.set(log=1)
        await link.cycles(40000)                            # the limit is 16,000
        assert link.get("state", 4) == [RESET, RESET], link.state()
        link.set(p_hold=0)
        await link.up(5000)
        await link.stop_log()
        assert "wait" in [m[0] for m in messages(s)] and "wait" not in [m[0] for m in messages(1 - s)]
        link.push(300)
        await link.drain()
        link.set(p_hold=1 << s, do_retrain=1)
        await link.cycles(1)
        link.set(do_retrain=0)
        await link.cycles(40000)
        state = link.get("state", 4)
        assert (state[s], state[1 - s]) == (ACTIVE, RETRAIN), link.state()      # it has not even stopped yet
        link.set(p_hold=0)
        await link.up(5000)
        link.push(300)
        await link.drain()
        assert [x["retrains"] for x in await link.quiet()] == [1, 1]
    for s in range(2):                                      # it asks for the link, but takes its time before it listens
        await link.reset()
        t = await link.up()
        await link.reset()
        link.set(log=1)
        await link.cycles(t - 170)                          # both have asked, no request has arrived yet
        link.set(p_hold=1 << s)
        await link.cycles(40000)
        assert link.get("state", 4) == [RESET, RESET], link.state()
        link.set(p_hold=0)
        await link.up(5000)
        await link.stop_log()
        said = [[m[0] for m in messages(x)] for x in range(2)]      # its partner has long answered and waits
        assert "wait" in said[s] and said[s].index("req") < said[s].index("wait") and "wait" not in said[1 - s], said
        assert "rsp" in said[1 - s], said
        link.push(300)
        await link.drain()


@test
async def late_answer(link):
    """A PHY against the rule, it delivers an old answer after the return to Active. This side begins too early: some flits
    are repeated, none is lost. If its new request gets lost at the same time, it will not ask again. Then the Retrain for
    repeats in vain mends the link, and without any flits the other side gives up at its time limit."""
    for side, lost, flits in itertools.product(range(2), (0, 1), (0, 200)):
        await link.reset(sb_mix=1, cfg_skew=40)
        await link.up()
        link.push(200)
        await link.drain()
        await link.quiet()                                  # all acknowledged, so nothing is repeated by itself later
        link.set(do_retrain=1)
        await link.cycles(1)
        link.set(do_retrain=0)
        rdi = lambda s: int(link.dut.r_pl_state_sts.value) >> 4 * s & 15
        await link.until(lambda: ACTIVE not in (rdi(0), rdi(1)), 200, step=1)
        await link.until(lambda: rdi(side) == ACTIVE, 500, step=1)
        hurt = int(link.dut.n_sb_hurt.value)
        link.set(sb_late=1 << side, cfg_sb_lose=share(lost))    # side 0 asks 40 cycles before side 1
        link.push([flits * (s == side) for s in range(2)])
        await link.cycles(1)
        link.set(sb_late=0)
        await link.cycles(20)
        link.set(cfg_sb_lose=0)
        what = f"side {side}, request lost {lost}, {flits} flits:"
        assert int(link.dut.n_sb_hurt.value) - hurt == lost, what
        if lost and not flits:
            await link.cycles(10000)
            state = link.get("state", 4)
            assert (state[side], state[1 - side]) == (ACTIVE, RETRAIN), (what, link.state())
            t = await link.until(lambda: link.get("state", 4) == [LINKERROR] * 2, 10000)
            cause = link.get("cause", 3)
            assert (cause[side], cause[1 - side]) == (E_PHY, E_TIME) and 5000 < t < 7000, (what, t, link.state())
            continue
        await link.drain(20000)
        await link.up()
        link.push(200)
        await link.drain()
        c = await link.quiet()
        assert int(link.dut.n_trains.value) == 1 + lost, (what, link.state())
        assert side == 0 or not flits or c[side]["repeated"] > 0, (what, link.state())     # side 1 has begun too early


@test
async def old_answer(link):
    """An answer from before a Retrain comes while the RDI is down: it does not count for the new request. This side waits for
    the new answer, so none of its flits meets a partner that does not listen yet."""
    for side, wait in itertools.product(range(2), (0, 1, 7, 40)):
        await link.reset(sb_mix=1, cfg_skew=40)
        await link.up()
        link.push(200)
        await link.drain()
        await link.quiet()
        link.set(do_retrain=1)
        await link.cycles(1)
        link.set(do_retrain=0)
        await link.until(lambda: int(link.dut.r_pl_state_sts.value) >> 4 * side & 15 != ACTIVE, 300, step=1)
        await link.cycles(wait)
        link.set(sb_late=1 << side)
        await link.cycles(1)
        link.set(sb_late=0)
        link.push(200)
        await link.up(1500)                                 # by the first request: a repeat comes after 2,000 cycles
        await link.drain()
        c = await link.quiet()
        assert [x["repeated"] for x in c] == [0, 0], (side, wait, link.state())


@test
async def gapless(link):
    """one flit per cycle in both directions at once, no NOP flits, 3 cycles more than the wire"""
    for lat in [x for x in (1, 8, 20) if 2 * x + 16 <= SLOTS]:      # as far as the retry buffer reaches
        await link.reset(cfg_lat=lat)
        await link.up()
        link.push(300)
        await link.drain()
        a, since = await link.quiet(), int(link.dut.cycle.value)
        link.set(lat_clr=1)
        await link.cycles(2)
        link.set(lat_clr=0)
        link.push(6000)
        t = await link.drain(step=1)
        b = await link.quiet()
        assert t <= 6000 + lat + 12, t
        assert link.get("lat_min") == [lat + 3] * 2 and link.get("lat_max") == [lat + 3] * 2
        nops = [y["nops"] - x["nops"] for x, y in zip(a, b)]
        # only at the end, for the flits that were still on the way when the own ones had run out
        assert max(nops) <= (lat + 5) // 8 + 2 and b[0]["repeated"] == b[1]["repeated"] == 0, nops
        assert [y["idle"] - x["idle"] for x, y in zip(a, b)] == [int(link.dut.cycle.value) - since - 6000] * 2
        # one direction alone: an acknowledgement for every 8 flits
        link.push((4000, 0))
        t = await link.drain(step=1)
        c = await link.quiet()
        assert t <= 4000 + lat + 12, t
        assert 500 <= c[1]["nops"] - b[1]["nops"] <= 502 and c[0]["nops"] == b[0]["nops"]


@test
async def random_traffic(link):
    """rates, stalls by the PHY, latencies; nothing broken"""
    rng = dice(11)
    for i in range(10):
        await link.reset(cfg_lat=rng.randint(1, 40), cfg_slow=rng.choice([0, 10]), cfg_trdy_pm=rng.choice([0, 0, 30, 300, 700]))
        rate = (rng.choice([1000, 900, 500, 100, 10]), rng.choice([1000, 900, 500, 100, 10]))
        n = [max(60, 4 * r) for r in rate]
        res, c = await logged(link, n, cfg_rate=rate)
        assert [x["crc"] for x in res] == [0, 0] and [x["seq"] for x in c] == [0, 0]
        assert [x["repeated"] for x in res] == [0, 0], res


@test
async def single_flits(link):
    """One flit alone in each direction, at every distance. Every second one names its own number and cannot carry the
    acknowledgement that is due: it has to go out behind it. The same with a loss and the Nak."""
    for lat in (1, 8):
        await link.reset(cfg_lat=lat)
        await link.up()
        for k in [k for k in range(40) for _ in range(2)]:
            link.push((1, 0))
            await link.cycles(k)
            link.push((0, 1))
            await link.cycles(435)                          # longer than the timer
        c = await link.quiet()
        assert [x["replays"] for x in c] == [0, 0], c
        for k in [k for k in range(40) for _ in range(2)]:
            link.set(cfg_lose=(share(1), 0))
            link.push((1, 0))
            await link.cycles(8)
            link.set(cfg_lose=0)
            link.push((1, 0))                               # shows that one is missing
            await link.cycles(k)
            link.push((0, 1))
            await link.drain(150, step=1)                   # by the Nak: the timer takes 375
            await link.cycles(40)
        c = await link.quiet()
        assert [x["replays"] for x in c] == [80, 0], c


@test
async def false_numbers(link):
    """Acks and Naks with a CRC that fits, but for flits that are acknowledged long since or were never sent: passed over"""
    rng = dice(89)
    write_plan(0, {})
    for rate in (1000, 100, 1000):
        # moved on by more than is in the buffer, but not so far that it comes round to the ones that may be new
        write_plan(1, {i: (LIE, rng.randint(SLOTS + 1, 234) + rng.choice([0, NAK])) for i in range(60, 4000, 7)})
        await link.reset(cfg_lat=8, plan_on=1)
        res, c = await logged(link, 3000, cfg_rate=(1000, rate))
        assert [x["replays"] for x in c] == [0, 0] and link.get("phy_hurt")[1] > 50, (c, link.get("phy_hurt"))


@test
async def number_zero(link):
    """The number 0 does not exist. An Ack or Nak with it says nothing: taken for the number before 1, it would release flits
    that have not arrived. First half of all flits say 0, but none gets lost: nothing is repeated. Then half of the
    acknowledgements do, and each flit around the change from 255 to 1 gets lost, one per run."""
    rng = dice(97)
    for n in range(-1, 18):
        flits = 2500 if n < 0 else 400
        for d in range(2):                                  # not to the very end: there a lost acknowledgement costs 375 cycles each
            plan = {i: (LIE, ZERO + rng.choice([0, NAK]) + ANY * (n < 0)) for i in range(40, flits - 20) if rng.random() < 0.5}
            write_plan(d, plan if n < 0 else {**plan, 244 + (n + 7 * d) % 18: (LOSE, 0)})
        await link.reset(cfg_lat=8, plan_on=1)
        res, c = await logged(link, flits)
        assert min(x["crc"] for x in c) > flits // 8, (n, c)                    # counted with the damaged flits
        assert [x["replays"] > 0 for x in c] == [n >= 0] * 2, (n, c)
    # Plain UCIe flits, between partners that know nothing of each other: every second flit names its own number. One that
    # calls itself 0 is treated like a damaged one and asked for at once, not left to the timer.
    for d in range(2):
        write_plan(d, {i: (LIE, ZERO + rng.choice([0, NAK]) + ANY) for i in range(30 + d, 6000, 31)})
        write_sb_plan(d, {OWN: (255, GONE)})
    await link.reset(cfg_lat=8, plan_on=1)
    res, c = await logged(link, 3000)
    assert int(link.dut.num_mode.value) == 0
    assert min(x["replays"] for x in c) > 20 and max(link.get("lat_max")) < 150, link.state()     # the timer takes 375
    for d in range(2):
        write_sb_plan(d, {})


@test
async def every_bit(link):
    """each of the 2048 bits of a flit inverted once: found, repeated once, handed over once"""
    order = list(range(2048))
    for d in range(2):
        dice(d).shuffle(order)
        write_plan(d, {50 + 60 * i: (FLIP, bit) for i, bit in enumerate(order)})
    await link.reset(cfg_lat=8, plan_on=1)
    await link.up()
    link.push(90000)
    await link.drain(400000, step=100)
    c = await link.quiet()
    # each found by the CRC, no flit taken, one repeat each, one cancel at most
    assert link.get("phy_hurt") == [2048, 2048], link.state()
    assert [x["crc"] for x in c] == [2048, 2048] and [x["replays"] for x in c] == [2048, 2048], c
    assert max(link.get("n_cancel")) <= 2048


@test
async def damage(link):
    """every kind of damage, alone and mixed, one flit in 20 to one in 1000, with files for the reference"""
    rng = dice(23)
    for i, kinds in enumerate([1, 2, 4, 8, 16, 32, 64, 127, 127, 127]):
        rate = rng.choice([0.05, 0.02, 0.005, 0.001])
        await link.reset(cfg_lat=rng.choice([1, 3, 8, 20]), cfg_kinds=kinds, cfg_err=(share(rate), share(rate * rng.choice([1, 0.1, 2]))),
                         cfg_trdy_pm=rng.choice([0, 0, 100]))
        res, c = await logged(link, (3000, 3000), cfg_rate=(rng.choice([1000, 1000, 600]), rng.choice([1000, 1000, 100])))
        assert [x["retrains"] for x in c] == [0, 0], c


@test
async def damage_long(link):
    """150,000 flits each way, one in 100 damaged"""
    await link.reset(cfg_lat=8, cfg_err=share(0.01))
    await link.up()
    link.push(150000)
    await link.drain(900000, step=200)
    c = await link.quiet()
    assert c[0]["replays"] > 1000 and c[1]["replays"] > 1000 and c[0]["retrains"] == 0, c


@test
async def lost_flits(link):
    """flits that vanish without a trace, singly and in runs, also Acks, Naks and whole repeats"""
    rng, trains = dice(31), 0
    for i in range(8):
        for d in range(2):
            plan, at = {}, 100
            while at < 4000:
                run = rng.choice([1, 1, 2, 3, 7, 8, 9, 16, 40])
                plan.update({at + k: (LOSE, 0) for k in range(run)})
                at += run + rng.choice([1, 2, 5, 20, 100, 400])
            write_plan(d, plan)
        await link.reset(cfg_lat=rng.choice([1, 8, 20]), plan_on=1)
        # 40 lost flits are more than five repeats if they are all acknowledgements: then a Retrain is due
        await logged(link, 2500, steady=None, cfg_rate=(1000, rng.choice([1000, 300, 30])))
        trains += int(link.dut.n_trains.value)
    assert trains <= 2
    await link.reset(cfg_lat=8, cfg_lose=share(1 / 60))
    res, c = await logged(link, 6000)
    assert c[0]["seq"] > 20 and c[1]["seq"] > 20, c


@test
async def doubled_flits(link):
    """flits that come twice"""
    rng = dice(37)
    for rate in (0.3, 0.02, 0.001):
        await link.reset(cfg_lat=rng.choice([1, 8, 20]), cfg_twice=share(rate))
        res, c = await logged(link, 4000, cfg_rate=(1000, 700))
    await link.reset(cfg_lat=8, cfg_twice=share(0.05), cfg_lose=share(0.02), cfg_err=share(0.02))
    await logged(link, 4000)


@test
async def framing_errors(link):
    """pl_error with and without a flit"""
    for rate in (0.05, 0.002):
        await link.reset(cfg_lat=8, cfg_frame=share(rate))
        await logged(link, 4000)


@test
async def second_error(link):
    """a second error at every distance from the first, in the same and in the other direction: hits what is on
    the way, the Nak, the repeat, the acknowledgements and the timer's repeat"""
    rng = dice(41)
    for one, two in [(FLIP, FLIP), (LOSE, LOSE), (LOSE, FLIP), (FLIP, LOSE), (FLIP, TWICE), (LOSE, MARK), (HOLE, JUNK)]:
        for other in (0, 1):
            plan = ({}, {})
            for k in range(1, 90):
                at = 100 + 250 * k
                plan[0][at] = (one, rng.randrange(2048))
                plan[other][at + k - (30 if other else 0)] = (two, rng.randrange(2048))
            for d in range(2):
                write_plan(d, plan[d])
            await link.reset(cfg_lat=8, plan_on=1)
            await link.up()
            link.push(24000)
            await link.drain(300000, step=100)
            c = await link.quiet()
            assert c[0]["retrains"] == 0 and c[0]["replays"] >= 80, c


@test
async def repeat_lost(link):
    """the first flit of the repeat is lost, too, up to four times in a row: asked for again at once, not by the timer"""
    plan, worst = {500: (LOSE, 0)}, []
    write_plan(1, {})
    for k in range(4):
        write_plan(0, plan)
        await link.reset(cfg_lat=8, plan_on=1)
        await logged(link, 1500)
        worst.append(link.get("lat_max")[0])
        c = link.counters()
        assert c[0]["replays"] == k + 1, (k, c)
        flits = ref.Wire(f"{WORK}/rtx0.bin").flit               # where did the last repeat begin?
        num = [f.number for f in flits]
        starts = [i for i in range(1, len(num)) if ref.steps(num[i], num[i - 1]) != 1 and not flits[i].nop]
        plan[starts[-1]] = (LOSE, 0)
    assert all(x <= 8 + 3 + (k + 1) * (2 * 8 + 15) for k, x in enumerate(worst)), worst


@test
async def all_errors(link):
    """everything at once, at rates up to one flit in 10"""
    rng = dice(43)
    for i in range(8):
        r = rng.choice([0.1, 0.03, 0.01])
        await link.reset(cfg_lat=rng.choice([1, 5, 8, 24]), cfg_err=(share(r), share(r * rng.random())), cfg_lose=share(r * rng.random()),
                         cfg_twice=share(r * rng.random()), cfg_frame=share(r * rng.random()), cfg_trdy_pm=rng.choice([0, 200]))
        await logged(link, 2500, limit=600000, steady=False, cfg_rate=(rng.choice([1000, 200]), rng.choice([1000, 200])))


@test
async def last_flits(link):
    """the end of a transfer is lost: only the timer can notice it"""
    rng = dice(47)
    for i in range(12):
        n = rng.randint(1, 40)
        write_plan(0, {n - 1 - k: (LOSE, 0) for k in range(rng.randint(1, n))} if i % 3 else {n - 1: (FLIP, 700)})
        write_plan(1, {})
        await link.reset(cfg_lat=8, plan_on=1)
        await link.up()
        link.push((n, 0))
        t = await link.drain(5000)
        assert t < 600, t
        await link.quiet()
    for i in range(4):                                      # or they arrive and nobody hears of it: acknowledged once more
        await link.reset(cfg_lat=8, cfg_lose=(0, share(1)))
        await link.up()
        link.push((rng.randint(1, 40), 0))
        await link.cycles(100)
        link.set(cfg_lose=0)
        await link.cycles(2500)
        c = await link.quiet()
        assert c[0]["replays"] == 1 and c[0]["retrains"] == 0, c
    for i in range(4):                                      # and the repeat loses its last flit: the others are answered all the same
        n = rng.randint(2, 40)
        write_plan(0, {2 * n - 1: (LOSE, 0)})
        write_plan(1, {})
        await link.reset(cfg_lat=8, plan_on=1, cfg_lose=(0, share(1)))
        await link.up()
        link.push((n, 0))
        await link.cycles(100)
        link.set(cfg_lose=0)
        await link.cycles(2500)
        c = await link.quiet()
        assert c[0]["replays"] == 1 and c[0]["repeated"] == n and c[0]["retrains"] == 0, (n, c)


@test
async def nak_at_the_time_out(link):
    """A Nak comes around the cycle in which the timer runs out, one cycle later from try to try. Up to that cycle the two
    reasons give one repeat and not two in a row; a Nak that comes later counts for itself; and in the end the flit
    that would show the gap comes behind the repeat."""
    await link.reset(cfg_lat=8)
    await link.up()
    link.push(20)
    await link.drain()
    before, repeats = (await link.quiet())[0]["replays"], []
    for wait in range(340, 385):
        link.push((1, 0), cfg_lose=[share(1), 0])           # this flit vanishes; the timer starts
        await link.cycles(8)
        link.set(cfg_lose=[0, 0])
        await link.cycles(wait - 8)
        link.push((1, 0))                                   # shows that one is missing: Nak
        await link.drain()
        now = (await link.quiet())[0]["replays"]
        repeats.append(now - before)
        before = now
    assert [n for n, _ in itertools.groupby(repeats)] == [1, 2, 1], repeats


@test
async def retrain_any_time(link):
    """the PHY trains again, with and without losing what is on the way, while flits, repeats and handshakes run"""
    rng = dice(53)
    for i in range(10):
        r = rng.choice([0, 0.01, 0.05])
        await link.reset(cfg_lat=rng.choice([1, 8, 20]), cfg_cut=i % 2, cfg_err=share(r), cfg_lose=share(r / 2), cfg_skew=rng.choice([0, 3, 40]),
                         cfg_slow=rng.choice([0, 0, 30]), cfg_sb_lat=rng.choice([10, 100, 400]), cfg_trdy_pm=rng.choice([0, 200]))
        link.set(log=1)
        await link.up()
        link.push(4000, cfg_rate=(1000, rng.choice([1000, 300])))
        for k in range(8):
            await link.cycles(rng.choice([1, 3, 10, 60, 200, 700]))
            if k % 4 != 3:
                n = int(link.dut.n_trains.value)
                link.set(do_retrain=1)                      # at the first cycle in which the PHY is Active, or later
                await link.until(lambda: int(link.dut.n_trains.value) > n, 5000, step=1)
            else:                                           # wish of a protocol layer
                link.set(p_retrain=rng.choice([1, 2, 3]))
                await link.cycles(1)
            link.set(do_retrain=0, p_retrain=0)
        await link.drain(200000)
        c = await link.quiet()
        await link.stop_log()
        ref.check_run(WORK, SLOTS, steady=False, trdy=False)
        n = int(link.dut.n_trains.value)                    # a side that was not Active again yet does not count one
        assert n >= 6 and all(1 <= x["retrains"] <= n for x in c), (n, [x["retrains"] for x in c])


@test
async def pause(link):
    """the PHY stops the traffic for a while and stays Active"""
    rng = dice(59)
    await link.reset(cfg_lat=8, cfg_err=share(0.003), cfg_trdy_pm=100)
    link.set(log=1)
    await link.up()
    link.push(6000, cfg_rate=(1000, 500))
    for k in range(25):
        await link.cycles(rng.choice([1, 5, 40, 200]))
        link.set(do_stall=1)
        await link.cycles(1)
        link.set(do_stall=0)
    await link.drain()
    c = await link.quiet()
    await link.stop_log()
    ref.check_run(WORK, SLOTS, steady=False, trdy=False)
    assert c[0]["retrains"] == 0 and c[0]["replays"] > 10


@test
async def dead_direction(link):
    """nothing gets through any more in one direction: repeats, one Retrain, then LinkError on both sides; or all is
    well again after the Retrain"""
    for heals in (True, False):
        for d in range(2):
            await link.reset(cfg_lat=8)
            await link.up()
            link.push(100000)
            await link.cycles(500)
            link.set(cfg_lose=[share(1) if k == d else 0 for k in range(2)])
            t = await link.until(lambda: int(link.dut.n_trains.value) == 1, 20000)
            assert 4 * 375 < t < 5 * 375 + 300, t           # REPLAY_TRIES repeats, each after its time
            if heals:
                link.set(cfg_lose=0)
                await link.drain(300000, step=200)
                c = await link.quiet()
                assert c[0]["retrains"] == c[1]["retrains"] == 1
            else:
                await link.until(lambda: link.get("state", 4) == [LINKERROR] * 2, 20000)
                # either side may be the first, as the acknowledgements of the other direction are lost, too
                assert set(link.get("cause", 3)) in ({E_PHY, E_RETRY}, {E_RETRY}), link.state()
                assert int(link.dut.n_trains.value) <= 2        # one attempt for each side
                link.clean()


@test
async def stuck_lane(link):
    """a lane at 0: every flit is found broken, nothing wrong goes through, the link is given up in the end"""
    lanes = [0, 1, 17, 62, 63] + dice(61).sample(range(64), 4)
    for lane in lanes:
        d = lane % 2
        await link.reset(cfg_lat=8)
        await link.up()
        link.push(100000)
        await link.cycles(300)
        link.set(cfg_stuck=1 << d, cfg_stuck_lane=lane)
        await link.until(lambda: link.get("state", 4) == [LINKERROR] * 2, 40000)
        link.clean()
        assert set(link.get("cause", 3)) in ({E_PHY, E_RETRY}, {E_RETRY}), link.state()
        assert 1 <= int(link.dut.n_trains.value) <= 2, link.state()
        crc = link.counters()[1 - d]["crc"]
        assert crc > 200, crc


@test
async def buffer_bit(link):
    """a bit flips in the retry buffer: without a repeat nobody sees it, with one the flit is never taken for good"""
    await link.reset(cfg_lat=8)
    await link.up()
    link.push(3000)
    for bit in (0, 991, 992, 1999, 1000):
        await link.cycles(200)
        link.set(mem_hit=1, mem_bit=bit)
        await link.cycles(1)
        link.set(mem_hit=0)
    await link.drain()
    for bit in (3, 1500, 991, 992, 2000 - 1):
        await link.reset(cfg_lat=8)
        await link.up()
        link.push(100000)
        await link.cycles(500)
        link.set(cfg_lose=(share(1), 0), mem_bit=bit)
        await link.cycles(40)                               # window closed, all flits of the buffer on their way
        link.set(cfg_lose=0, mem_hit=1)
        await link.until(lambda: link.get("state", 4) == [LINKERROR] * 2, 40000)
        link.clean()
        assert link.get("cause", 3)[0] == E_RETRY, link.state()


@test
async def sideband_losses(link):
    """messages get lost or damaged: the link comes up all the same, and again after a Retrain"""
    rng = dice(67)
    hurt = 0
    for i in range(12):
        await link.reset(cfg_lat=8, cfg_sb_lose=share([0.15, 0, 0.07][i % 3]), cfg_sb_err=share([0, 0.15, 0.07][i % 3]),
                         cfg_slow=rng.choice([0, 100]), cfg_sb_lat=rng.choice([20, 300]))
        await link.up(60000)
        for k in range(2):
            link.push(500)
            await link.drain(60000)
            link.set(do_retrain=1)
            await link.cycles(1)
            link.set(do_retrain=0)
            await link.until(lambda: int(link.dut.n_trains.value) == k + 1, 200)
        link.push(500)
        await link.drain(60000)
        c = await link.quiet()
        hurt += int(link.dut.n_sb_hurt.value)
    assert hurt > 20, hurt


@test
async def retrain_and_losses(link):
    """The PHY trains again at any moment of the handshake while messages on the sideband get lost, with many flits, a few or
    none: every time both sides are Active again after a bounded time, and every flit arrives. Without flits nothing but
    the handshake itself can mend what a lost message has done."""
    rng = dice(61)
    hurt = 0
    rdi = lambda: [int(link.dut.r_pl_state_sts.value) >> 4 * s & 15 for s in range(2)]
    for i in range(50):
        sb = rng.choice([10, 100, 300])
        await link.reset(cfg_lat=rng.choice([1, 8]), cfg_skew=rng.choice([0, 3, 40]), cfg_slow=rng.choice([0, 0, 30]), cfg_cut=i % 2,
                         cfg_sb_lat=sb, cfg_sb_lose=share(0.1))
        await link.up(60000)
        for k in range(rng.randint(1, 4)):
            link.push(rng.choice([(0, 0), (0, 0), (1, 0), (0, 1), (100, 100)]))
            n = int(link.dut.n_trains.value)
            link.set(do_retrain=1)
            await link.until(lambda: int(link.dut.n_trains.value) > n, 100, step=1)
            link.set(do_retrain=0)
            await link.until(lambda: ACTIVE not in rdi(), 1000, step=1)
            await link.until(lambda: rdi() == [ACTIVE, ACTIVE], 2000, step=1)
            if rng.random() < 0.7:                          # in the middle of the handshake, which takes 2 to 3 times sb
                await link.cycles(rng.randint(1, 3 * sb + 60))
            else:
                await link.up(60000)
        await link.up(60000)
        await link.drain(60000)
        await link.quiet()
        assert link.get("cause", 3) == [0, 0], link.state()
        hurt += int(link.dut.n_sb_hurt.value)
    assert hurt > 30, hurt


@test
async def sideband_bits(link):
    """Each bit of each message wrong once. The packet is dropped and counted, and so is the one behind a damaged header without
    data, for it may be the data of the damaged one. Every packet gives back one credit (checked in the PHY model), and the
    link comes up after a repeat."""
    write_plan(0, {})
    write_plan(1, {})
    for kind, size in ((OWN, 64), (CAP, 128), (REQ, 64), (RSP, 64)):
        for bit in range(size // 2):
            bits = [bit, bit + size // 2]                   # of what side 0 sends, side 1 sends
            for s in range(2):
                write_sb_plan(s, {kind: (1, bits[s])})
            await link.reset(plan_on=1, cfg_sb_lat=20)
            await link.up(9000)
            link.push(20)
            await link.drain()
            c = await link.quiet()
            # Bit 63 is the parity of the data. The capabilities that have lost "data follow" (bit 0, 2 or 3) are two packets.
            costs = [1 if b > 62 or kind == CAP and b not in (0, 2, 3) else 2 for b in bits[::-1]]
            if kind != RSP:                                 # with a flit of the partner nobody needs its answer any more
                assert [x["sb"] for x in c] == costs, (kind, bits, costs, link.state())
            assert int(link.dut.n_trains.value) == 0 and link.get("cause", 3) == [0, 0], (kind, bits, link.state())
    for s in range(2):
        write_sb_plan(s, {})


@test
async def data_as_message(link):
    """A foreign message with data whose opcode has lost the bit "data follow": the PHY hands over the data as a packet of
    their own, and here they read like a Req.Active. Nobody answers it, and the messages after it count again."""
    async def between_packets():
        # Replies to unrelated traffic can cross either edge of the log.
        # A sender keeps valid high for all words of a packet. Start and
        # stop only when both senders are idle, keeping every reply intact.
        await link.until(lambda: int(link.dut.r_lp_cfg_vld.value) == 0, 64, step=1)

    await link.reset(sb_alien=1)
    await link.up()
    link.push(200)
    await link.drain()
    for two in (0, 1):
        for i in range(12):
            before = await link.quiet()
            await between_packets()
            link.set(log=1, sb_fake=3, sb_fake2=two)
            await link.cycles(1)
            link.set(sb_fake=0)
            await link.cycles(300)
            await between_packets()
            await link.stop_log()
            said = [[m[0] for m in messages(s) if m[0] not in REFUSALS] for s in range(2)]
            assert said == [[], []], (two, i, said)
            assert [x["sb"] - y["sb"] for x, y in zip(await link.quiet(), before)] == [2 + two] * 2, (two, i, link.state())
        link.set(do_retrain=1)
        await link.cycles(1)
        link.set(do_retrain=0)
        await link.until(lambda: link.get("state", 4) == [RETRAIN, RETRAIN], 300, step=1)
        await link.up(1500)                                 # by the first request: a repeat comes after 2,000 cycles
        link.push(200)
        await link.drain()


@test
async def vendor_message_lost(link):
    """The vendor message tells that the sender understands numbered flits. If it gets lost while the capabilities arrive, it is
    asked for again and both directions run with numbers. Only a partner that never sends it gets plain flits, and that
    after a bounded time."""
    write_plan(0, {})
    write_plan(1, {})
    for sides, times in itertools.product((1, 2, 3), (1, 2, 3, 255)):
        for s in range(2):
            write_sb_plan(s, {OWN: (times if sides >> s & 1 else 0, GONE)})
        await link.reset(plan_on=1)
        t = await link.up(20000)
        what = f"of sides {sides:02b} {times} messages lost, up after {t} cycles:"
        assert t < (2000 * times if times < 255 else 10000) + 1500, (what, link.state())
        mode = [int(link.dut.num_mode.value) >> s & 1 for s in range(2)]
        assert mode == [int(times < 255 or not sides >> 1 - s & 1) for s in range(2)], (what, mode)
        await link.reset(plan_on=1)
        await logged(link, 300)
        assert link.get("cause", 3) == [0, 0], link.state()
    # a partner that never sends it and whose capabilities come late: the wait for the message begins when they are there
    write_sb_plan(0, {})
    write_sb_plan(1, {OWN: (255, GONE), CAP: (5, GONE)})
    await link.reset(plan_on=1)
    t = await link.up(25000)
    assert t > 16000 and int(link.dut.num_mode.value) == 2 and link.get("cause", 3) == [0, 0], (t, link.state())
    for s in range(2):
        write_sb_plan(s, {})


@test
async def sideband_damage(link):
    """a wrong bit in the capabilities is no reason to give up: the packet is dropped and asked for again; and a
    sideband so slow that requests are repeated before the answer can be there"""
    write_plan(0, {})
    write_plan(1, {})
    for sides in (1, 2, 3):
        for s in range(2):
            write_sb_plan(s, {CAP: (sides >> s & 1, 64 + 5)})
        await link.reset(plan_on=1)
        t = await link.up(9000)
        assert t > 2000, t
        link.push(300)
        await link.drain()
        c = await link.quiet()
        assert [x["sb"] for x in c] == [sides >> 1, sides & 1], c
    await link.reset(cfg_sb_lat=3000)
    await link.up(60000)
    link.push(300)
    await link.drain()
    await link.quiet()


@test
async def garbled_capabilities(link):
    """Two wrong bits in the capabilities: the parity fits, but they seem to lack what we need. Once that is no reason to give up,
    they are asked for again; twice in a row it is. When good ones have come before, it does not count any more."""
    write_plan(0, {})
    write_plan(1, {})
    two = PAIR + 64 + 5                                     # streaming and retry
    for side in range(2):
        other = 1 - side
        plans = {"once": ({CAP: (1, two)}, {}), "twice": ({CAP: (2, two)}, {}),
                 "after good ones": ({CAP: (ONLY + 1, two)}, {CAP: (1, GONE)}), "once, then silence": ({CAP: (1, two)}, {})}
        for what, (ours, theirs) in plans.items():
            write_sb_plan(side, ours)
            write_sb_plan(other, theirs)
            await link.reset(plan_on=1)
            if what in ("once", "after good ones"):
                t = await link.up(20000)
                assert 2000 < t < 3500 and int(link.dut.n_sb_hurt.value) == len(ours) + len(theirs), (what, t, link.state())
                await link.quiet()
                assert link.get("cause", 3) == [0, 0], (what, link.state())
                continue
            if what != "twice":
                await link.until(lambda: int(link.dut.n_sb_hurt.value) == 1, 1000)
                await link.cycles(50)
                link.set(cfg_sb_lose=share(1))
            t = await link.until(lambda: link.get("state", 4) == [LINKERROR] * 2, 20000)
            # in the silence the time limit of the other side runs out in nearly the same cycle
            assert link.get("cause", 3)[other] == E_CAP and link.get("cause", 3)[side] in (E_PHY, E_TIME)[:1 + (what != "twice")], (what, t, link.state())
    for s in range(2):
        write_sb_plan(s, {})


@test
async def foreign_packets(link):
    """register accesses, completions, vendor packets and messages for others on the sideband: the adapter passes
    over them, gives their credits back (rule in link_rules) and does its own work as if they were not there"""
    for i in range(8):
        await link.reset(sb_alien=1, cfg_sb_lat=(100, 300)[i % 2], cfg_sb_lose=share((0, 0.1)[i // 4]))
        await link.up(60000)
        for k in range(2):
            link.push(500)
            await link.drain(60000)
            link.set(do_retrain=1)
            await link.cycles(1)
            link.set(do_retrain=0)
            await link.until(lambda: int(link.dut.n_trains.value) == k + 1, 200)
        link.push(500)
        await link.drain(60000)
        c = await link.quiet()
        assert [x["sb"] for x in c] == [0, 0] == link.get("cause", 3), c
        assert min(link.get("n_alien")) > 100, link.get("n_alien")


WISH_L1, WISH_L2, WISH_PARITY, WISH_RESET, WISH_DISABLE = 0x0304, 0x0308, 0x0700, 0x0309, 0x030C       # code and subcode of the messages
NO_POWER, NO_PARITY = 0x0402, 0x0801


async def wish(link, what, sides=3):
    """the message `what` of the partner comes to the adapters of these sides; the cycle"""
    link.set(sb_what=what, sb_ask=sides)
    await link.cycles(1)
    link.set(sb_ask=0)
    return int(link.dut.cycle.value)


@test
async def power_states(link):
    """The partner asks for L1 or L2, which we do not have. It gets the refusal 1 to 2 us later, our link stays Active, and the
    flits go on without a gap: with none under way, both directions full, in the middle of repeats, before, during and right
    after a Retrain. Wishes while one is open get one answer together, a later one gets its own."""
    rng = dice(101)
    asked = lambda what: dict(sb_mix=1, sb_watch=NO_POWER, cfg_lat=8)
    for what, sides in itertools.product((WISH_L1, WISH_L2), (1, 2, 3)):
        want = [sides & 1, sides >> 1]
        # nothing under way; every message that goes out
        await link.reset(**asked(what))
        await link.up()
        link.push(20)
        await link.drain()
        await link.quiet()
        link.set(log=1)
        t = await wish(link, what, sides)
        await link.cycles(2500)
        await link.stop_log()
        assert [tuple(m[0] for m in messages(s)) for s in range(2)] == [REFUSALS[:1] * n for n in want], (what, sides)
        assert all(1000 <= at - t <= 1020 for at, n in zip(link.get("said_at"), want) if n), (t, link.get("said_at"))
        # both directions full
        since = int(link.dut.cycle.value)
        link.push(5000)
        await link.cycles(rng.randint(100, 3500))
        await wish(link, what, sides)
        await link.drain(step=1)
        assert int(link.dut.cycle.value) - since <= 5000 + 8 + 12, "gaps"
        c = await link.quiet()
        assert link.get("n_said") == [2 * n for n in want] and [x["repeated"] for x in c] == [0, 0], (what, sides, link.get("n_said"))
        # more than half of the time in a repeat, one wish after the other
        link.push(12000, cfg_err=share(0.05))
        for k in range(8):
            t = await wish(link, what, sides)
            await link.until(lambda: link.get("n_said") == [(3 + k) * n for n in want], 1100)
            assert all(1000 <= at - t <= 1020 for at, n in zip(link.get("said_at"), want) if n), (t, link.get("said_at"))
            await link.cycles(rng.randint(1, 60))
        assert min(link.get("n_good")) < link.goal[0], "all flits were through before the last wish"
        await link.drain()
        c = await link.quiet()
        assert min(x["replays"] for x in c) > 200 and [x["retrains"] for x in c] == [0, 0] == link.get("cause", 3), c
    # a Retrain begins so many cycles before or after the wish; it takes about 550
    for what, k in itertools.product((WISH_L1, WISH_L2), (-640, -555, -545, -500, -300, -60, -1, 0, 1, 300, 600, 990, 1000, 1010)):
        await link.reset(**asked(what), cfg_err=share(0.01))
        await link.up()
        link.push(4000)
        await link.cycles(100)
        for step in sorted(((0, "wish"), (k, "train"))):
            if step[1] == "wish":
                t = await wish(link, what)
            else:
                link.set(do_retrain=1)
                await link.cycles(1)
                link.set(do_retrain=0)
            await link.cycles(max(abs(k) - 1, 0) * (step[0] == min(k, 0)))
        await link.until(lambda: link.get("n_said") == [1, 1], 1200)
        assert all(1000 <= at - t <= 1020 for at in link.get("said_at")), (what, k, t, link.get("said_at"))
        await link.drain()
        c = await link.quiet()
        assert [x["retrains"] for x in c] == [1, 1] and link.get("cause", 3) == [0, 0] and link.get("state", 4) == [ACTIVE] * 2, (what, k, c)
    # several wishes
    await link.reset(**asked(0))
    await link.up()
    link.push(60000)
    t = await wish(link, WISH_L1)
    for what in (WISH_L1, WISH_L2, WISH_L1):
        await link.cycles(300)
        await wish(link, what)
    await link.cycles(1500)
    assert link.get("n_said") == [1, 1] and all(1000 <= at - t <= 1020 for at in link.get("said_at")), (t, link.get("said_at"))
    for k in range(985, 1015):                              # the second one comes when the answer to the first goes out
        n = link.get("n_said")
        first = await wish(link, WISH_L2)
        await link.cycles(k)
        t = await wish(link, WISH_L1)
        await link.cycles(1100)
        own = t - first > 1000                              # the time of the first is over: no more part of it, not even in that very cycle
        assert link.get("n_said") == [x + 1 + own for x in n], (k, t - first, n, link.get("n_said"))
        assert all(1000 <= at - (t if own else first) <= 1020 for at in link.get("said_at")), (k, first, t, link.get("said_at"))
    await link.drain()
    c = await link.quiet()
    assert [x["retrains"] for x in c] == [0, 0] == link.get("cause", 3), c


@test
async def other_wishes(link):
    """A partner that wants to test the link with parity while it runs is refused at once. LinkReset and Disable over the sideband
    get no answer (a PHY that takes the link down shows it at the RDI, see phy_states). The link stays Active."""
    for what, answer in ((WISH_PARITY, REFUSALS[1:]), (WISH_RESET, ()), (WISH_DISABLE, ())):
        await link.reset(sb_mix=1, sb_watch=NO_PARITY)
        await link.up()
        await link.cycles(300)
        link.set(log=1)
        link.push(2000)
        await link.cycles(100)
        t = await wish(link, what)
        await link.drain(step=1)
        c = await link.quiet()
        await link.stop_log()
        assert [tuple(m[0] for m in messages(s)) for s in range(2)] == [answer] * 2, what
        assert not answer or max(link.get("said_at")) <= t + 20
        assert [x["retrains"] for x in c] == [x["repeated"] for x in c] == [0, 0] == link.get("cause", 3), c


@test
async def phy_states(link):
    """States of the RDI the adapter has not asked for. Active.PMNAK is Active. In L1, L2, Reset or a state without a name the PHY is asked
    for Active: if it comes back that is a Retrain and no flit is lost, if not, the link ends at the time limit. LinkReset
    and Disabled end it at once. Before the first Active there is no limit."""
    rng = dice(103)
    rdi = lambda: [int(link.dut.r_lp_state_req.value) >> 4 * s & 15 for s in range(2)]
    await link.reset(phy_show=3, phy_state=RESET)
    await link.cycles(40000)                                # the limit is 16,000
    assert link.get("state", 4) == [RESET] * 2 and link.get("cause", 3) == [0, 0], link.state()
    link.set(phy_show=0)
    await link.up(2000)
    since = int(link.dut.cycle.value)
    link.push(4000)
    await link.cycles(500)
    link.set(phy_show=3, phy_state=PMNAK)
    await link.drain(step=1)
    assert int(link.dut.cycle.value) - since <= 4000 + 8 + 12, "gaps"
    c = await link.quiet()
    assert [x["retrains"] for x in c] == [x["repeated"] for x in c] == [0, 0], c
    for state in (L1, L2, RESET, 2, 5, 6, 7, 13, 14, 15):
        await link.reset()
        await link.up()
        for k, stay in enumerate((rng.choice([1, 2, 3, 5]), rng.randint(50, 3000), 14000 if state in (L1, L2) else 300)):
            link.push(1000)
            await link.cycles(rng.randint(50, 700))
            link.set(phy_show=3, phy_state=state)
            await link.cycles(stay)
            if stay > 50:
                assert link.get("state", 4) == [RETRAIN] * 2 and rdi() == [ACTIVE] * 2, (state, stay, link.state())
            link.set(phy_show=0)
            await link.until(lambda: [x["retrains"] for x in link.counters()] == [k + 1] * 2, 100)
            await link.up(1500)
            await link.drain()
            await link.quiet()
        assert link.get("cause", 3) == [0, 0]
    for state, when in itertools.product((L1, L2, RESET), ("Active", "before the capabilities are there")):
        await link.reset()
        if when == "Active":
            await link.up()
            link.push(300)
            await link.cycles(100)
        else:
            await link.until(lambda: rdi() == [ACTIVE] * 2, 1000, step=1)
            await link.until(lambda: int(link.dut.r_pl_state_sts.value) == ACTIVE * 17, 1000, step=1)
        link.set(phy_show=3, phy_state=state)
        t = await link.until(lambda: link.get("state", 4) == [LINKERROR] * 2, 20000)
        t -= 100 * (when != "Active")                       # the capabilities still come in, and the time counts from there
        assert 16000 <= t <= 16060 and link.get("cause", 3) == [E_PHY] * 2, (state, when, t, link.state())
    for state in (LINKRESET, DISABLED, LINKERROR):
        await link.reset()
        await link.up()
        link.push(5000)
        await link.cycles(rng.randint(100, 900))
        link.set(phy_show=3, phy_state=state)
        t = await link.until(lambda: link.get("state", 4) == [LINKERROR] * 2, 20, step=1)
        await link.cycles(100)
        assert t <= 4 and link.get("cause", 3) == [E_PHY] * 2 and [x["retrains"] for x in link.counters()] == [0, 0], (state, t, link.state())
    # A PHY against the rule: only one of the two sees it. The other knows of no new beginning and does not ask for one. With flits
    # the Retrain for repeats in vain mends the link, without any it ends at the time limit.
    for side, flits in itertools.product(range(2), (0, 500)):
        await link.reset()
        await link.up()
        link.push(flits)
        await link.cycles(60)
        link.set(phy_show=1 << side, phy_state=L2)
        await link.cycles(300)
        link.set(phy_show=0)
        if flits:
            await link.drain()
            await link.up()
            c = await link.quiet()
            # one real Retrain; this side was not Active again by then and does not count it, so each has one
            assert [x["retrains"] for x in c] == [1, 1] and int(link.dut.n_trains.value) == 1, (side, link.state())
        else:
            await link.until(lambda: link.get("state", 4) == [LINKERROR] * 2, 20000)
            assert (link.get("cause", 3)[side], link.get("cause", 3)[1 - side]) == (E_TIME, E_PHY), (side, link.state())


@test
async def wish_to_retrain(link):
    """a protocol layer asks for a Retrain"""
    await link.reset(cfg_lat=8)
    await link.up()
    link.push(20000)
    for k, side in enumerate((1, 2, 3)):
        await link.cycles(500)
        link.set(p_retrain=side)
        await link.cycles(1)
        link.set(p_retrain=0)
        await link.until(lambda: link.get("state", 4) == [RETRAIN, RETRAIN], 1000, step=1)
        await link.up()
        assert int(link.dut.n_trains.value) == k + 1
    await link.drain()
    assert [x["retrains"] for x in await link.quiet()] == [3, 3]


@test
async def no_answer(link):
    """a partner that never answers, or cannot retry"""
    await link.reset(cfg_sb_lose=share(1))
    t = await link.until(lambda: LINKERROR in link.get("state", 4), 40000)
    assert 16000 < t < 17000 and E_TIME in link.get("cause", 3), (t, link.state())
    for side in range(2):
        await link.reset(swap_cap=1 << side)
        await link.until(lambda: link.get("state", 4) == [LINKERROR] * 2, 5000)
        assert link.get("cause", 3)[1 - side] == E_CAP and link.get("cause", 3)[side] == E_PHY, link.state()


@test
async def link_error(link):
    """LinkError from the PHY and from either protocol layer reaches both ends, whatever is going on; a reset helps"""
    rng = dice(71)
    for i in range(24):
        await link.reset(cfg_lat=8, cfg_sb_lat=50, cfg_err=share(0.02))
        if i >= 3:
            await link.up()
            link.push(100000)
        await link.cycles(rng.randint(100, 900))
        if i >= 9:                                      # in any moment of a Retrain
            link.set(do_retrain=1)
            await link.cycles(1)
            link.set(do_retrain=0)
            await link.cycles(rng.randint(1, 600))
        what = ("do_linkerror", "p_linkerror")[i % 3 > 0]
        side = i % 3 - 1
        link.set(**{what: 1 if i % 3 == 0 else 1 << side})
        await link.cycles(1)
        link.set(**{what: 0})
        t = await link.until(lambda: link.get("state", 4) == [LINKERROR] * 2, 1000, step=1)
        assert t < (10 if i % 3 == 0 else 70), t
        cause = link.get("cause", 3)
        assert cause == [E_PHY, E_PHY] if i % 3 == 0 else (cause[side], cause[1 - side]) == (E_PROT, E_PHY), (i, cause)
        link.clean()
        n = link.get("phy_sent")
        await link.cycles(300)
        assert link.get("state", 4) == [LINKERROR] * 2 and link.get("phy_sent") == n
        link.clean()
    await link.reset()
    await link.up()
    link.push(500)
    await link.drain()


@test
async def reset_any_time(link):
    """a reset of both dies in the middle of traffic, errors and repeats"""
    rng = dice(73)
    for i in range(12):
        await link.reset(cfg_lat=8, cfg_err=share(0.05), cfg_lose=share(0.02))
        await link.cycles(rng.randint(10, 400))
        if i % 3:
            await link.up()
            link.push(100000)
            await link.cycles(rng.randint(1, 900))
        link.clean()
    await link.reset()
    await logged(link, 500)


@test
async def partner_reset(link):
    """One die alone is reset, as the HBF register BUCR allows. The numbers of the two do not fit any more: the
    link has to end, before the other die takes a Nak of the new beginning for an acknowledgement."""
    rng = dice(79)
    for i in range(16):
        s = i % 2
        await link.reset(cfg_lat=rng.choice([1, 8, 20]))
        await link.up()
        link.push(100000, cfg_rate=(rng.choice([1000, 300]), rng.choice([1000, 300])))
        await link.cycles(rng.randint(300, 1300))       # the last sideband packets have arrived by then
        link.set(die_rst=1 << s)
        await link.cycles(rng.randint(1, 60))
        link.set(die_rst=0)
        await link.until(lambda: link.get("state", 4) == [LINKERROR] * 2, 2000, step=1)
        cause = link.get("cause", 3)
        assert (cause[1 - s], cause[s]) == (E_PART, E_PHY), (i, cause)
        link.clean()
    for late in (1, 40, 300, 5000):                     # after the reset of both, one die may come back later
        for s in range(2):
            await link.reset(die_rst=1 << s)
            await link.cycles(late)
            link.set(die_rst=0)
            await link.up()
            link.push(300)
            await link.drain()
            assert link.get("cause", 3) == [0, 0]
