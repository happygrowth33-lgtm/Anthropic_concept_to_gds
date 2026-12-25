#!/usr/bin/env python3
"""Two questions of an outside review: how often does a repeat begin that the timer has started, and is a request on the
sideband repeated if it gets lost right after a retrain?

  python tb/ucie/adapter/test_review_adapter.py             with a build of the bench (shared with run.py func)
  REUSE=1 python tb/ucie/adapter/test_review_adapter.py     with the build that is there
  TESTCASE=<name> ...                                       one test only
"""
import sys

if __name__ == "__main__":
    import run
    run.SETS["review"] = ("tb_ucie_adapter", "test_review_adapter")
    run.record = lambda *_: None                            # nothing goes to results/
    sys.exit(run.bench("review", {}) > 0)

from adapter_lib import ACTIVE, share, test
from cocotb.triggers import RisingEdge


@test
async def timer_starts_once(link):
    """All flits arrive, but their acknowledgements are lost for 100 cycles. 375 cycles later the timer starts a repeat.
    It has to begin once and to count once."""
    bad = []
    for n in (1, 7, 35, 64):
        await link.reset(cfg_lat=8, cfg_lose=(0, share(1)))
        await link.up()
        link.push((n, 0))
        await link.cycles(100)
        link.set(cfg_lose=0)
        steps, old = [], 0
        for t in range(100, 2600):
            await RisingEdge(link.dut.clk)
            new = link.counters()[0]["replays"]
            if new != old:
                steps.append((t, new))
                old = new
        c = await link.quiet()
        link.dut._log.info(f"{n} flits: the counter of repeats moves in (cycle, new value) {steps}; "
                           f"flits sent again {c[0]['repeated']}, Retrains {c[0]['retrains']}")
        if len(steps) != 1 or c[0]["repeated"] != n:
            bad.append((n, steps, c[0]["repeated"]))
    assert not bad, bad


@test
async def lost_request(link):
    """The PHY trains again, and the first Req.Active of side 0 afterwards gets lost on the sideband. It has to be repeated
    (header of ucie_adapter_lsm). Then the same with a second retrain that begins while the answers to the requests of the
    first one are under way: side 0 has an answer already, so it does not ask again, and side 1 waits for a request that
    never comes. Flits of side 0 do not help: side 1 still listens since the first handshake and acknowledges them."""
    limit = 40000                                           # SB_REPEAT is 2,000 here and SB_LIMIT 16,000
    bad = []
    for gaps in ((0,), (0, 260), (0, 275), (0, 290)):       # cycles from the start of the first retrain
        await link.reset(cfg_lat=8, cfg_sb_lat=100, cfg_skew=40)
        await link.up()
        link.push((0, 200))
        await link.drain()
        await link.quiet()
        link.push((0, 200))
        for k, gap in enumerate(gaps):
            await link.cycles(gap - (gaps[k - 1] + 1 if k else 0))
            link.set(do_retrain=1)
            await link.cycles(1)
            link.set(do_retrain=0)
        rdi = lambda: int(link.dut.r_pl_state_sts.value) & 15       # of side 0
        await link.until(lambda: rdi() != ACTIVE, 100, step=1)
        await link.until(lambda: rdi() == ACTIVE, 500, step=1)
        hurt = int(link.dut.n_sb_hurt.value)
        link.set(cfg_sb_lose=share(1))                      # side 0 asks at once, side 1 not before 40 cycles later
        await link.cycles(20)
        link.set(cfg_sb_lose=0)
        hurt = int(link.dut.n_sb_hurt.value) - hurt
        assert hurt == 1, hurt
        say, t = f"{len(gaps)} retrain(s) {gaps}, one message lost: ", 0
        while t < limit and not (link.get("state", 4) == [ACTIVE, ACTIVE] and link.get("n_good") == link.goal):
            await link.cycles(20)
            t += 20
        if t < limit:
            link.dut._log.info(say + f"all flits there after {t} cycles")
            continue
        link.dut._log.info(say + f"after {limit} cycles still states {link.get('state', 4)} (1 Active, 11 Retrain), causes "
                           f"{link.get('cause', 3)}, flits arrived {link.get('n_good')} of {link.goal}")
        old = link.counters()[0]
        link.push((300, 0))
        await link.cycles(10000)
        new = link.counters()[0]
        link.dut._log.info(f"    300 flits of side 0 more, 10000 cycles later: states {link.get('state', 4)}, flits arrived "
                           f"{link.get('n_good')} of {link.goal}, repeats of side 0 {new['replays'] - old['replays']}, "
                           f"retrains {int(link.dut.n_trains.value)}")
        bad.append(gaps)
    assert not bad, f"the link does not come back after retrains at {bad}"
