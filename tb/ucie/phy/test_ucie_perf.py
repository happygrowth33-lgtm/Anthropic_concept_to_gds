"""Latency, bandwidth and times of two logical PHYs. The delay of front end and wire is a number of the model
(parameter DLY of tb/ucie/lane_model.sv), so it is listed separately."""
import os

import cocotb

from pair import PS, RETRAIN, Pair
from record import save

PARAMS = dict(p.split("=") for p in os.environ.get("PHY_PARAMS", "").split(",") if p)
DLY = int(PARAMS.get("DLY", 3))


@cocotb.test()
async def latency(dut):
    """From the cycle in which the RDI takes a flit to the cycle in which the other RDI shows it, for bit offsets
    0..31, skews of 0 and random phases of the clocks."""
    p = Pair(dut, 1)
    rows = []
    for offset in range(0, 32, 2):
        for i in range(2):
            p.die[i].lanes(offset + i, [8] * 69)
        for x in p.die:
            x.stamp = True
        await p.start()
        for x in p.die:
            x.queue += p.flits(20)
        await p.drained()
        p.check()
        for i in range(2):
            for s, g in zip(p.die[i].sent_ps, p.die[1 - i].got_ps):
                rows.append((offset + 1 - i, (g - s) / PS))
    lat = [r[1] for r in rows]
    by = {o: round(sum(l for k, l in rows if k == o) / sum(k == o for k, _ in rows), 2) for o in sorted({r[0] for r in rows})}
    dut._log.info(f"latency RDI to RDI {min(lat):.2f}..{max(lat):.2f}, mean {sum(lat) / len(lat):.2f} cycles, of these {DLY} to {DLY + 1} in the model")
    save(latency_cycles=dict(min=round(min(lat), 2), mean=round(sum(lat) / len(lat), 2), max=round(max(lat), 2), model_of_front_end=DLY,
                             mean_by_bit_offset=by))


@cocotb.test()
async def times(dut):
    """Bring-up and retrain with random lanes, none and some of them broken."""
    p = Pair(dut, 2)
    rows = {}
    for bad in (0, 1, 2):
        up, again = [], []
        for _ in range(4):
            for i in range(2):
                p.conditions(i, sorted(x for h in range(2) for x in p.random.sample(range(32 * h, 32 * h + 32), bad)))
            await p.start()
            up.append(p.age())
            p.die[0].want = RETRAIN
            await p.until(lambda: any(x.state == RETRAIN for x in p.die), 3000, "no Retrain")
            t = p.age()
            await p.active()
            again.append(p.age() - t)
        rows[f"{2 * bad} broken lanes per direction"] = dict(bring_up=[min(up), max(up)], retrain=[min(again), max(again)])
        dut._log.info(f"{2 * bad} broken lanes: cycles to Active {min(up)}..{max(up)}, retrain {min(again)}..{max(again)}")
    save(cycles_min_max=rows)


@cocotb.test()
async def bandwidth(dut):
    """Gapless traffic both ways."""
    p = Pair(dut, 3)
    for i in range(2):
        p.conditions(i, p.bad_lanes())
    await p.start()
    n = 4000
    for x in p.die:
        x.queue += p.flits(n)
    await p.drained()
    p.check()
    cycles = max(x.got_at[-1] - x.got_at[0] + 1 for x in p.die)
    dut._log.info(f"{n} flits in {cycles} cycles")
    save(bandwidth=dict(flits=n, cycles=cycles, bytes_per_cycle_and_direction=256 * n / cycles))
