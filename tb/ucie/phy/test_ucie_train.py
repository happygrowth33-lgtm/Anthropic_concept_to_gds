"""Training of two logical PHYs over the model of the lanes: does the link come up by itself, and what
happens if it cannot, or if it has to be trained again?"""
import random

import cocotb
from cocotb.triggers import RisingEdge

import ucie_ref as ref
from pair import ACTIVE, LINKERROR, RESET, RETRAIN, S_SBINIT, Listener, Pair, afe_mask, mask
from record import SHIFT, save

# training states in the order of UCIe, those that exist here
ORDER = [0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x07, 0x0A, 0x0D, 0x13, 0x16, 0x17]
AGAIN = [0x17, 0x15, 0x0A, 0x0D, 0x13, 0x16, 0x17]
TRAINERROR = 0x18


def table(value):
    return [value >> 8 * i & 255 for i in range(4)]


async def exchange(p, n=30):
    """n flits each way, all arrive, and those that were waiting before."""
    start = [len(x.sent) + len(x.queue) for x in p.die]
    for x in p.die:
        x.queue += p.flits(n)
    await p.drained()
    p.check()
    assert all(len(x.sent) == s + n for x, s in zip(p.die, start))


@cocotb.test()
async def plain(dut):
    """No offset, no skew, no error. The states are passed in their order."""
    p = Pair(dut, 1)
    await p.start()
    dut._log.info(f"active after {p.age()} cycles")
    await exchange(p)
    assert all(x.history == ORDER for x in p.die), p.die[0].history


@cocotb.test()
async def what_is_said(dut):
    """Every message on the sideband, with one broken lane per direction: names in the order of UCIe, each request
    answered once, and the contents: parameters, results of the tests, repair. Then the same for a retrain. Two equal
    dies would agree on a wrong code or field; here it shows."""
    p = Pair(dut, 15)
    bad = [[5], [40]]                           # arriving at die 0, at die 1
    for i in range(2):
        p.conditions(i, bad[i])
    await p.start(wait=False)
    ear = [Listener(x) for x in p.die]
    await p.active()
    await exchange(p)
    said = [x.messages() for x in ear]
    for i in range(2):
        (requests, _), (_, answers) = said[i], said[1 - i]
        first = [n for n, _, _ in requests].index("SBINIT done")
        assert ear[i].clocks >= 5 and first >= 1 and all(r == ("SBINIT out of reset", 0, None) for r in requests[:first])
        requests = requests[first:]
        assert [r[0] for r in requests] == ref.SETUP + ref.AT_SPEED == [a[0] for a in answers]
        good, repair = 2**64 - 1, sum(x << 8 * k for k, x in enumerate(ref.repaired_pins(bad[1 - i])[1]))
        ask = {"MBINIT.PARAM configuration": ref.PARAMETERS, "MBINIT.REPAIRMB apply repair": repair}
        assert [r[1:] for r in requests] == [(0, ask.get(r[0])) for r in requests]
        told = {k: v for k, v in enumerate(a[1:] for a in answers)}
        expected = {1: (0, ref.PARAMETERS), 3: (15, None), 4: (1, None), 5: (0, good - (1 << bad[1 - i][0])), 7: (0, good),
                    10: (1, None), 11: (0, good)}
        assert told == {k: expected.get(k, (0, None)) for k in range(len(answers))}
    before = [[len(y) for y in x] for x in said]
    p.die[0].want = RETRAIN
    await p.until(lambda: p.die[0].state == RETRAIN, 5000, "no retrain")
    p.die[0].want = ACTIVE
    await p.active()
    await exchange(p)
    for x, n in zip(ear, before):
        for said, k in zip(x.messages(), n):
            assert [y[0] for y in said[k:]] == ref.RETRAIN
            assert said[k + 1][1] == 2          # goes on in SPEEDIDLE


@cocotb.test()
async def random_lanes(dut):
    """Random offset, skew and phases, new ones after the change of the rate, up to four broken lanes in each
    direction, one die later than the other: the link comes up and the right lanes are replaced."""
    p = Pair(dut, 2)
    for n in range(8):
        bad = [p.bad_lanes(1 if n < 4 else 2) for _ in range(2)]
        for i in range(2):
            p.conditions(i, bad[i])
        later = p.random.choice([0, 1, 700, 5000])
        await p.start(later=later, wait=False)
        for x in p.die:
            x.queue += p.flits(20)              # the adapters cannot wait: the first flits show if one die starts too early
        await p.active()
        dut._log.info(f"broken {bad}, second die {later} cycles later: active after {p.age()} cycles")
        for i in range(2):
            assert table(p.die[i].get("tx_map")) == ref.repaired_pins(bad[1 - i])[1], f"map of die {i}, broken {bad[1 - i]}"
        await exchange(p)


@cocotb.test()
async def by_itself(dut):
    """The normal case a hundred times: one dead data lane per direction, random bit offset, skew and clock phases,
    new ones after the change of the rate, one die up to 2000 cycles later. The link comes up at the first attempt, the
    map names the dead lane, flits pass."""
    p = Pair(dut, 16)
    took = []
    for _ in range(100):
        bad = [[p.random.randrange(64)] for _ in range(2)]
        for i in range(2):
            p.conditions(i, bad[i])
        later = p.random.randrange(2000)
        await p.start(later=later)
        took.append(p.age() - later)
        for i in range(2):
            assert table(p.die[i].get("tx_map")) == ref.repaired_pins(bad[1 - i])[1], f"map of die {i}, broken {bad[1 - i]}"
            assert TRAINERROR not in p.die[i].history
        await exchange(p, 5)
    dut._log.info(f"{len(took)} times up, cycles {min(took)}..{max(took)}, mean {sum(took) / len(took):.0f}")
    save(one_dead_lane_per_direction=dict(times=len(took), cycles_min=min(took), cycles_mean=round(sum(took) / len(took)), cycles_max=max(took)))


@cocotb.test()
async def adapter_waits(dut):
    """One adapter asks for Active long after the other: neither PHY goes to Active before, no flit is lost. Not
    even if the late PHY's request is lost on the sideband and only its answer comes through: then the other one
    is Active and has to wait with its flits."""
    p = Pair(dut, 14)
    for late, lost in ((0, 0), (1, 0), (0, 1), (1, 1)):
        for i in range(2):
            p.conditions(i, p.bad_lanes(1))
        await p.start(wait=False)
        p.die[late].want = RESET
        for x in p.die:
            x.queue += p.flits(20)
        await p.until(lambda: all(x.get("pl_inband_pres") for x in p.die), 60_000, "training did not end")
        await p.cycles(3 * 2**13 + 500)         # some requests are repeated in the meantime
        assert all(x.state == RESET and not x.got for x in p.die), [x.state for x in p.die]
        other = p.die[1 - late]
        dropped = other.get("sb_errs")
        other.set("sb_flip", lost)
        p.die[late].want = ACTIVE
        await p.active()
        other.set("sb_flip", 0)
        await exchange(p)
        assert other.get("sb_errs") == dropped + lost


@cocotb.test()
async def edge_lanes(dut):
    """Broken lanes at the ends of the halves and next to each other."""
    p = Pair(dut, 3)
    for a, b in (([0, 31, 32, 63], [0, 1, 62, 63]), ([30, 31, 32, 33], [31, 32])):
        for i, bad in enumerate((a, b)):
            p.conditions(i, bad)
        await p.start()
        assert table(p.die[1].get("tx_map")) == ref.repaired_pins(a)[1]
        assert table(p.die[0].get("tx_map")) == ref.repaired_pins(b)[1]
        await exchange(p)


@cocotb.test()
async def lane_fails_at_speed(dut):
    """A lane works at 4 GT/s and breaks at 32: found and replaced in LINKSPEED, next to one broken from the start."""
    p = Pair(dut, 4)
    p.conditions(0, [20])
    p.conditions(1, [])
    await p.start(wait=False)
    await p.until(lambda: p.die[0].get("ltsm") == 0x0D, 60_000, "no VALTRAINCENTER")
    p.die[0].set("dead", mask([20, 9]))
    p.die[1].set("dead", mask([50]))
    await p.active()
    assert table(p.die[1].get("tx_map")) == [9, 20, 255, 255]
    assert table(p.die[0].get("tx_map")) == [255, 255, 50, 255]
    assert 0x14 in p.die[1].history, "no REPAIR"
    await exchange(p)


@cocotb.test()
async def front_end_reports(dut):
    """The front end could not centre a receiver: the lane counts as broken although its bits are right."""
    p = Pair(dut, 5)
    p.die[0].set("afe_good", afe_mask([12, 40]))
    p.conditions(1, [1])
    await p.start()
    assert table(p.die[1].get("tx_map")) == [12, 255, 40, 255]
    assert table(p.die[0].get("tx_map")) == [1, 255, 255, 255]
    await exchange(p)


@cocotb.test()
async def sideband_errors(dut):
    """Bits on the sideband turn at random, 1500 apart on average: some packets are lost in every training,
    asked for again, and the link comes up."""
    p = Pair(dut, 6)
    lost, longest = 0, 0
    for n in range(4):
        for i in range(2):
            p.conditions(i, p.bad_lanes(1))
            p.die[i].set("sb_mean", 1500)
        await p.start(timeout=400_000)
        lost += sum(x.get("sb_errs") for x in p.die)
        longest = max(longest, p.age())
        dut._log.info(f"active after {p.age()} cycles, packets dropped {[x.get('sb_errs') for x in p.die]}")
        for x in p.die:
            x.set("sb_mean", 0)
        await exchange(p, 10)
    save(bring_up_with_sideband_errors=dict(bits_between_errors=1500, packets_dropped=lost, longest_cycles=longest))
    assert lost >= 4


@cocotb.test()
async def every_answer_lost_once(dut):
    """The k-th packet that arrives at die 0 is broken, for every k of a training, three per training."""
    p = Pair(dut, 7)
    for n in range(7):
        for i in range(2):
            p.conditions(i, [3] if i else [])
        hit = [n + 2, n + 9, n + 16]                # the first ones are clock patterns
        await p.start(wait=False)

        async def spoil():
            phy = p.die[0]
            count, bits = 0, 0
            sts = dut.sb_groups[0]
            while True:
                await RisingEdge(phy.clk)
                k = int(sts.value)
                phy.set("sb_flip", int(k + 1 in hit))
        task = cocotb.start_soon(spoil())
        await p.active(400_000)
        task.cancel()
        p.die[0].set("sb_flip", 0)
        dut._log.info(f"packets {hit} broken: active after {p.age()} cycles")
        await exchange(p, 5)


@cocotb.test()
async def beyond_repair(dut):
    """Three broken lanes in one half, or a broken lane whose spare lane is broken as well: four trainings
    fail, then both dies report a fatal error."""
    p = Pair(dut, 8)
    p.conditions(0, [])
    p.conditions(1, [3, 64])
    await p.start(wait=False)
    await p.until(lambda: all(x.get("pl_trainerror") for x in p.die), 200_000, "no training error")
    assert p.die[0].history.count(TRAINERROR) == 4, [hex(h) for h in p.die[0].history]
    p.conditions(0, [32, 40, 63])
    p.conditions(1, [])
    await p.start(wait=False)
    await p.until(lambda: all(x.get("pl_trainerror") for x in p.die), 200_000, "no training error")
    dut._log.info(f"given up after {p.age()} cycles")
    save(three_broken_lanes_given_up_after_cycles=p.age())
    await p.cycles(200)
    assert all(x.state == LINKERROR and not x.get("pl_inband_pres") for x in p.die)
    # the die that finds the three lanes passes TRAINERROR every time, the other one hears of it
    assert p.die[1].history.count(TRAINERROR) == 4, [hex(h) for h in p.die[1].history]
    # reset is the way out
    p.conditions(0, [32, 63])
    await p.start()
    await exchange(p)


@cocotb.test()
async def no_valid_lane(dut):
    """The valid lane is broken, or the forwarded clock does not run: time runs out, the training starts again,
    and succeeds as soon as the trouble is over."""
    p = Pair(dut, 9)
    for what in ("valid", "clock"):
        for i in range(2):
            p.conditions(i)
        if what == "valid":
            p.die[0].set("dead", 1 << 68)
        await p.start(wait=False)
        if what == "clock":
            await p.until(lambda: p.die[0].get("ltsm") == S_SBINIT, 2000, "SBINIT")
            await p.cycles(200)
            next(c for c in p.clocks if c.signal is dut.rx_clk_1).stop()
        await p.until(lambda: any(TRAINERROR in x.history for x in p.die), 60_000, "no TRAINERROR")
        assert not any(x.state == ACTIVE for x in p.die)
        if what == "valid":
            p.die[0].set("dead", 0)
            await p.active()
            await exchange(p)


@cocotb.test()
async def retrain(dut):
    """Asked for by one adapter, by the other, by both at once, while flits run: none is lost, the repair stays."""
    p = Pair(dut, 10)
    bad = [[5], [33, 60]]
    for i in range(2):
        p.conditions(i, bad[i])
    p.die[0].stall_delay = 7
    await p.start()
    for x in p.die:
        x.history.clear()
    for who in ((0,), (1,), (0, 1)):
        for x in p.die:
            x.queue += p.flits(120)
            x.gap = 0.2
        await p.cycles(60)
        before = [x.get("retrains") for x in p.die]
        for i in who:
            p.die[i].want = RETRAIN
        await p.until(lambda: any(x.state == RETRAIN for x in p.die), 3000, "no Retrain")
        t = p.age()
        await p.cycles(300)
        assert all(x.state == RETRAIN and x.get("pl_inband_pres") for x in p.die)
        await p.active(30_000)
        dut._log.info(f"asked by {who}: {p.age() - t} cycles from Retrain to the first flit")
        await p.drained()
        p.check()
        assert [x.get("retrains") for x in p.die] == [b + 1 for b in before]
    for i, x in enumerate(p.die):
        assert x.history == AGAIN + 2 * AGAIN[1:], [hex(h) for h in x.history]
        assert table(x.get("tx_map")) == ref.repaired_pins(bad[1 - i])[1]


@cocotb.test()
async def link_error(dut):
    """An adapter gives the link up: both dies go to LinkError and stay there; the other die hears of it even if
    the first message is lost. Reset is the way out."""
    p = Pair(dut, 11)
    for lost in (False, True):
        await p.start()
        x, y = p.die[lost], p.die[1 - lost]
        for d in p.die:
            d.queue += p.flits(5000)
        await p.cycles(50)
        y.set("sb_flip", int(lost))
        x.set("lp_linkerror", 1)
        await p.cycles(3)
        x.set("lp_linkerror", 0)
        await p.cycles(5)
        assert x.state == LINKERROR and not x.get("pl_trdy")
        await p.cycles(1000)
        y.set("sb_flip", 0)
        assert (y.state == LINKERROR) != lost
        await p.until(lambda: y.state == LINKERROR, 9000, "other die still active")
        await p.cycles(2000)
        assert x.state == y.state == LINKERROR and not x.get("pl_trainerror")
    await p.start()
    await exchange(p)


@cocotb.test()
async def one_die_restarts(dut):
    """Reset of one die alone. During training the other one starts again and both come up. In Active its adapter
    has to know: LinkError."""
    p = Pair(dut, 12)
    for state in (0x02, 0x05, 0x13):
        for i in range(2):
            p.conditions(i)
        await p.start(wait=False)
        await p.until(lambda: p.die[1].get("ltsm") == state, 60_000, f"state {state}")
        p.die[1].rst.value = 0
        await p.cycles(50)
        p.die[1].rst.value = 1
        await p.active()
        dut._log.info(f"reset in state {state:#x}: active after {p.age()} cycles")
        await exchange(p, 10)
    p.die[1].rst.value = 0
    await p.cycles(50)
    p.die[1].rst.value = 1
    await p.until(lambda: p.die[0].state == LINKERROR, 5000, "die 0 has not noticed")
    assert p.die[0].get("pl_trainerror")


@cocotb.test()
async def adapter_packets(dut):
    """Sideband packets of both adapters during traffic and retraining: all arrive, once, whole, in order."""
    p = Pair(dut, 13)
    p.die[0].set("skew", 0)
    await p.start()
    rng = random.Random(13 + SHIFT)
    sent, got = [[], []], [[], []]

    async def sender(i):
        x, credits, words = p.die[i], 4, []
        while True:
            await RisingEdge(x.clk)
            credits += x.get("pl_cfg_crd")
            assert credits <= 4
            if not words and credits and len(sent[i]) < 60 and rng.random() < 0.05:
                d = rng.getrandbits(64) if rng.random() < 0.5 else None
                h = ref.message(rng.getrandbits(8), rng.getrandbits(8), rng.getrandbits(16), d, src=1, dst=ref.ADAPTER)
                sent[i].append((h, d))
                credits -= 1
                words = [h & 0xFFFFFFFF, h >> 32 & 0x3FFFFFFF] + ([d & 0xFFFFFFFF, d >> 32] if d is not None else [])
            x.set("lp_cfg_vld", bool(words))
            if words:
                x.set("lp_cfg", words.pop(0))

    async def taker(i):
        x, words, back = p.die[i], [], 0
        while True:
            await RisingEdge(x.clk)
            if x.get("pl_cfg_vld"):
                words.append(x.get("pl_cfg"))
                if len(words) == (4 if words[0] & 31 in ref.WITH_DATA else 2):
                    got[1 - i].append((words[0] | words[1] << 32, words[2] | words[3] << 32 if len(words) == 4 else None))
                    words = []
                    back += 1
            give = back > 0 and rng.random() < 0.1
            back -= give
            x.set("lp_cfg_crd", give)
    for i in range(2):
        cocotb.start_soon(sender(i))
        cocotb.start_soon(taker(i))
    for _ in range(2):
        for x in p.die:
            x.queue += p.flits(200)
        await p.cycles(100)
        p.die[1].want = RETRAIN
        await p.until(lambda: p.die[0].state == RETRAIN, 5000, "no Retrain")
        await p.active()
    await p.until(lambda: all(len(s) == 60 for s in sent), 60_000, "packets not sent")
    await p.cycles(1500)
    assert got == sent and not any(x.get("sb_errs") for x in p.die)
    await p.drained()
    p.check()
