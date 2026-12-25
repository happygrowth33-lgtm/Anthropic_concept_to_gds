"""Partner without numbered flits (build with NUM1=0): both directions are plain UCIe flits of format 6.

Damaged flits are found as always. A flit that vanishes without a trace is not, if the next one is an Ack flit: the
receiver counts it as the missing one. How often that happens is the reason for the number in the CRC.
"""
import json
import os

import adapter_ref as ref
from adapter_lib import SLOTS, WORK, dice, share, test


@test
async def plain_damage(link):
    """broken flits, against the reference"""
    rng = dice(83)
    for i in range(6):
        rate = rng.choice([0.05, 0.02, 0.005])
        await link.reset(cfg_lat=rng.choice([1, 8, 20]), cfg_err=share(rate), cfg_trdy_pm=rng.choice([0, 100]))
        link.set(log=1)
        await link.up()
        link.push(3000, cfg_rate=(1000, rng.choice([1000, 200])))
        await link.drain()
        assert int(link.dut.num_mode.value) == 0
        await link.quiet()
        await link.stop_log()
        ref.check_run(WORK, SLOTS, trdy=int(link.dut.cfg_trdy_pm.value) == 0)


@test
async def plain_silent_loss(link):
    """flits that vanish: measured, not required to work"""
    res = {}
    for name, cfg in {"lost": dict(cfg_lose=share(1 / 400)), "doubled": dict(cfg_twice=share(1 / 400))}.items():
        hurt = wrong = 0
        for seed in range(20):
            await link.reset(cfg_lat=8, **cfg)
            await link.up()
            await link.cycles(seed)
            link.push(3000)
            for _ in range(400):                            # up to the first wrong flit: the scoreboard loses the thread there
                await link.cycles(10)
                if sum(link.get("n_bad")) or link.get("n_good") == link.goal:
                    break
            hurt += sum(link.get("phy_hurt"))
            wrong += sum(link.get("n_bad")) > 0
        res[name] = dict(flits_hurt=hurt, runs=20, runs_with_wrong_data_at_the_fdi=wrong)
    res["note"] = "plain UCIe flits; 20 runs, each stopped at the first wrong flit; with the number in the CRC there is none (tests lost_flits, doubled_flits)"
    with open(f"{os.environ['RESULTS']}/{os.environ['TAG']}.json", "w") as f:
        json.dump(res, f, indent=1)
    assert res["lost"]["runs_with_wrong_data_at_the_fdi"] > 0, res              # otherwise the extension is not needed
