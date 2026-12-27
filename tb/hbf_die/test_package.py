"""All sixteen NPU host links, real base-die channels and the miniature weight images."""

import cocotb

from host import CAUSE, Die
from test_die_whole import begin


@cocotb.test()
async def test_package(dut):
    die = Die(dut)
    pages = int(cocotb.plusargs["package_pages"])
    assert die.n == 16
    await begin(die, skew=False)
    dut.tr_stall_pm.value = 100

    def counts(name, channels=die.all):
        return [die.get(name, c) for c in channels]

    async def complete(name):
        def reached(goal):
            for fault in ("n_lost", "n_refused"):
                assert not die.one(fault), (fault, counts(fault))
            return min(counts(name)) >= goal

        for goal in [*range(100, pages, 100), pages]:
            await die.until(lambda: reached(goal), 400_000, lambda: f"{name} stuck at {counts(name)}", step=250)
            dut._log.info("%s at least %d pages on all channels", name, goal)
        await die.every(lambda c: die.drain(c, 400_000))
        assert counts(name) == [pages] * die.n

    die.traffic(1)
    await complete("n_wr")
    die.quiet_check()

    # Drain the three reset targets first. Other channels read continuously.
    resets = {0: 0, 7: 1, 15: 2}
    live = [c for c in die.all if c not in resets]
    starts = counts("s_starts")
    dut.tr_wr_pm.value = 0
    for c in live:
        die.traffic(1, c)
    await die.until(lambda: min(counts("n_rd", live)) >= 2, 100_000, "all peers reading")
    before = counts("n_rd", live)
    await die.every(lambda c: die.bucr(c, resets[c], main=(c == 7)), resets)
    delta = [a - b for a, b in zip(counts("n_rd", live), before)]
    dut._log.info("BUCR %s, peer pages read during reset and recovery %s", resets, delta)
    assert min(delta) > 0, "a peer stopped completing reads during recovery"
    assert await die.every(lambda c: die.aon(CAUSE, c), resets) == [4 + k for k in resets.values()]
    assert die.one("ready"), "stack lost READY"
    await die.until(lambda: die.get("s_run", 15), 400_000, "channel 15 restarts")
    await die.enable(15)
    die.traffic(1)
    await complete("n_rd")
    assert counts("s_starts") == [n + (c == 15) for c, n in enumerate(starts)]
    assert counts("n_beats") == [pages * 64] * die.n
    for name in ("n_lost", "n_refused", "n_open"):
        assert not die.one(name), (name, counts(name))
    die.quiet_check()
    dut._log.info("PACKAGE %d channels, %d writes, %d reads, %d beats PASS",
                  die.n, sum(counts("n_wr")), sum(counts("n_rd")), sum(counts("n_beats")))
