"""Flits over two trained PHYs: gapless, with errors on the lanes, with clocks that wander, and what a
retrain can and cannot save. The PHY does not repeat flits, that is the work of the adapter."""
import cocotb
from cocotb.triggers import RisingEdge

from pair import ACTIVE, PS, RETRAIN, Pair, mask
from record import save

VALID = 68


def table(value):
    return [value >> 8 * i & 255 for i in range(4)]


async def up(dut, seed, wander=False, lanes=1, **more):
    p = Pair(dut, seed)
    for i in range(2):
        p.conditions(i, p.bad_lanes(lanes))
    await p.start(wander=wander, **more)
    return p


def differ(a, b):
    """Numbers of the flits that are not the same, both lists being complete."""
    assert len(a) == len(b), f"{len(a)} flits sent, {len(b)} arrived"
    return [k for k in range(len(a)) if a[k] != b[k]]


@cocotb.test()
async def gapless(dut):
    """3000 flits each way at once: one per cycle goes in and one per cycle comes out."""
    p = await up(dut, 1)
    for x in p.die:
        x.queue += p.flits(3000)
    await p.drained()
    p.check()
    for x in p.die:
        assert x.sent_at[-1] - x.sent_at[0] == 2999, "the PHY was not ready all the time"
        assert x.got_at[-1] - x.got_at[0] == 2999, "holes between the flits that arrive"
        assert not any(x.errs) and not x.get("frame_errs")


@cocotb.test()
async def pauses(dut):
    """Random pauses between the flits, from hardly any to long ones."""
    p = await up(dut, 2)
    for a, b in ((0.05, 0.5), (0.5, 0.95), (0.9, 0.0)):
        p.die[0].gap, p.die[1].gap = a, b
        for x in p.die:
            x.queue += p.flits(400)
        await p.drained()
    p.check()


@cocotb.test()
async def wandering_clocks(dut):
    """Both forwarded clocks drift: a whole cycle to and fro within gapless traffic, again and again."""
    p = await up(dut, 3, wander=True)
    rng = p.random
    for n in range(4):
        for x in p.die:
            x.queue += p.flits(1000)
        way = [rng.choice([-1, 1]) for _ in range(2)]
        for step in range(2):
            # 480 cycles at 0.2 % one way, then back; never more than 0.96 cycles from the start of the burst
            for i in range(2):
                p.period[i] = PS + 2 * way[i] * (1 - 2 * step)
            await p.cycles(480)
        p.period = [PS, PS]
        await p.drained()
    p.check()
    assert all(x.get("retrains") == 0 for x in p.die)


@cocotb.test()
async def too_much_drift(dut):
    """A clock that runs away during gapless traffic: the FIFO overflows, the PHY stops the traffic by itself, trains
    again and goes on. Some flits arrive broken, none is missing."""
    p = await up(dut, 4, wander=True)
    p.die[0].queue += p.flits(1500)
    p.die[1].queue += p.flits(1500)
    p.period[1] = PS - 5
    await p.cycles(500)
    p.period[1] = PS
    await p.until(lambda: p.die[0].get("retrains") == 1, 2000, "no retrain")
    await p.active()
    await p.drained()
    bad = differ(p.die[0].sent, p.die[1].got)
    dut._log.info(f"{len(bad)} broken flits, numbers {bad[:3]}..{bad[-3:]}")
    save(overflow_breaks_flits=len(bad))
    assert 0 < len(bad) < 200 and max(bad) < 700, bad
    assert p.die[1].sent == p.die[0].got


@cocotb.test()
async def bit_errors(dut):
    """Random wrong bits on all lanes: as many broken flits as calculated, none lost or doubled."""
    p = await up(dut, 5)
    n, every = 2500, 20_000                     # bits between two errors
    for x in p.die:
        x.set("mean", every)
        x.queue += p.flits(n)
    await p.drained()
    share = 1 - (1 - 1 / every) ** 2048
    for i in range(2):
        a, b = p.die[i].sent, p.die[1 - i].got
        bad = differ(a, b)
        turned = sum(bin(a[k] ^ b[k]).count("1") for k in bad)
        dut._log.info(f"{len(bad)} broken flits, {share * n:.0f} expected, {turned} wrong bits, "
                      f"{sum(p.die[1 - i].errs)} with a framing error, {p.die[1 - i].get('frame_errs')} counted")
        assert abs(len(bad) - share * n) < 5 * (share * n) ** 0.5
        assert abs(turned - n * 2048 / every) < 6 * (n * 2048 / every) ** 0.5
        assert 0 < sum(p.die[1 - i].errs) < 0.01 * n
    assert all(x.get("retrains") == 0 for x in p.die)


async def flip(p, i, lanes, ui, cycles=1):
    """Turns the bits ui of all given lanes that arrive at die i, for some words."""
    x = p.die[i]
    await RisingEdge(x.clk)
    x.set("flip_ui", ui)
    x.set("flip", mask(lanes))
    await p.cycles(cycles)
    x.set("flip", 0)


@cocotb.test()
async def bursts(dut):
    """A disturbance over all data lanes breaks the flits it hits and no other. One over five bits of the
    valid lane is reported with the flit, which counts."""
    p = await up(dut, 6)
    x, y = p.die
    x.queue += p.flits(600)
    await p.cycles(60)
    for ui in (1, 0xFF, 0xFFFFFFFF):
        await flip(p, 1, range(64), ui)
        await p.cycles(40)
    await flip(p, 1, [VALID], 0x1F0)
    await p.drained()
    bad = differ(x.sent, y.got)
    dut._log.info(f"broken flits {bad}, framing errors with {[k for k, e in enumerate(y.errs) if e]}")
    assert 3 <= len(bad) <= 6                   # the disturbance is not cut where the flits are
    assert 1 <= sum(y.errs) <= 2 and not set(bad) & {k for k, e in enumerate(y.errs) if e}


@cocotb.test()
async def valid_lost(dut):
    """A flit whose framing is gone is not delivered, and everything behind it is descrambled wrong, until a
    retrain that the adapter asks for. Afterwards all is well."""
    p = await up(dut, 7)
    x, y = p.die
    x.queue += p.flits(300)
    await p.cycles(100)
    await flip(p, 1, [VALID], 0xFFFFFFFF, 2)
    await p.drained()
    assert len(y.got) < len(x.sent), "a flit without framing was counted"
    first = next(k for k in range(len(y.got)) if y.got[k] != x.sent[k])
    assert not set(y.got[first + 1:]) & set(x.sent[first:]) - {0}
    y.want = RETRAIN
    await p.until(lambda: x.state == RETRAIN, 5000, "no Retrain")
    await p.active()
    start = len(x.sent), len(y.sent)
    y.got.clear()
    x.queue += p.flits(300)
    await p.drained()
    assert y.got == x.sent[start[0]:]


@cocotb.test()
async def lane_breaks(dut):
    """A data lane breaks in Active, then a second one: every flit is broken; after a retrain the lane is
    replaced and the flits are right."""
    p = await up(dut, 8, lanes=0)
    x, y = p.die
    dead = []
    for lane in (44, 60):
        x.queue += p.flits(200)
        await p.cycles(100)
        dead.append(lane)
        y.set("dead", mask(dead))
        y.set("dead_val", 1 << 60)
        await p.drained()
        bad = differ(x.sent, y.got)
        assert len(bad) > 50
        y.want = RETRAIN
        await p.until(lambda: x.state == RETRAIN, 5000, "no Retrain")
        t = p.age()
        await p.active()
        dut._log.info(f"lane {lane} replaced {p.age() - t} cycles after Retrain")
        save(**{f"retrain_with_repair_of_lane_{lane}_cycles": p.age() - t})
        x.sent.clear()
        y.got.clear()
        x.queue += p.flits(200)
        await p.drained()
        assert differ(x.sent, y.got) == []
        x.sent.clear()
        y.got.clear()
    assert table(x.get("tx_map")) == [255, 255, 44, 60] and table(y.get("tx_map")) == [255] * 4


@cocotb.test()
async def valid_disturbed(dut):
    """Malformed words on the valid lane, now and then: nothing happens. Many of them: the PHY asks for the
    retrain by itself, both dies stop at the stall handshake, and the link is up again when the trouble is over."""
    p = await up(dut, 9)
    x, y = p.die
    x.queue += p.flits(200)
    for _ in range(12):
        await flip(p, 1, [VALID], 0x10)
        await p.cycles(1100)
    assert y.get("frame_errs") == 12 and x.state == y.state == ACTIVE and not y.get("retrains")
    for d in p.die:
        d.queue += p.flits(1500)
    await p.cycles(100)
    y.set("flip_ui", 0x10)
    y.set("flip", 1 << VALID)
    await p.until(lambda: y.state == RETRAIN, 3000, "no Retrain")
    y.set("flip", 0)
    await p.active()
    await p.drained()
    p.check()                                   # one wrong bit of eight does not lose a flit
    assert y.get("frame_errs") >= 8 and sum(y.errs) > 8
    assert [d.get("retrains") for d in p.die] == [1, 1]
