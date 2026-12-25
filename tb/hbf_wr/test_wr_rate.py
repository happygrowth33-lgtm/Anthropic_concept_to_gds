"""How fast the write path is, and how long it takes planes away from the read path. Full number of planes, real times.

The host keeps as many pages open as the write path allows: the next one comes when one is answered. The rows go to
rate.json in the build folder, run.py puts them into results/hbf_wr_rate.json."""
import json
import os

import cocotb
import numpy as np

from bench_wr import NP, NPG, NU, WORK, Bench, page_of

ROUNDS = int(os.environ.get("ROUNDS", "4"))     # pages per place in the table
ROWS = {}


def keep(dut, name, **row):
    ROWS[name] = {k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()}
    (WORK / "rate.json").write_text(json.dumps(ROWS))
    dut._log.info("%s: %s", name, ROWS[name])


async def stream(dut, name, tprog, rounds=ROUNDS, cut=1, **cfg):
    """Pages 1, 2, ... of a block on all planes, NU of them open all the time."""
    b = await Bench(dut, cfg_tprog=300, cfg_ters=200, cfg_lat=12).start()
    for k in range(0, NP, NU):
        await b.play([x for pl in range(k, min(k + NU, NP)) for x in b.whole(page_of(1, 0, pl), port=pl % 4, id=pl)])
    await b.rest()
    await b.set(cfg_tprog=tprog, **cfg)
    base, n = b.n, rounds * NU
    assert n <= (NPG - 1) * NP
    t0 = int(dut.now.value)
    cmds = []
    for i in range(n):
        page = page_of(1, 1 + i // NP, i % NP)
        cmds += b.whole(page, port=i % 4, id=i % 128, dly=-(base + i - NU + 1) if i >= NU else 0)
    await b.begin(cmds)
    await b.end(limit_us=(rounds + 2) * (tprog // 1000 + 5) * 2, step=200)
    c = await b.check()
    assert c.stat["good"] == b.n
    done = np.sort([x.t_b for x in c.cmds if x.t >= t0])
    # from the end of the first wave to the end of the last one: NU pages less
    part = min(NU, NP)
    span = done[-1] - done[part - 1]
    rate = (n - part) * 4096 / span                                             # bytes per cycle = GB/s at 1 GHz
    ideal = part * 4096 / tprog
    over = np.array([o[0] for o in c.over if o[1] == "P" and o[3] > t0])
    wait = np.array([x.t_b - x.t for x in c.cmds if x.t >= t0])
    keep(dut, name, pages=n, open=NU, planes=NP, tprog_ns=tprog, GB_per_s=float(rate), ideal_GB_per_s=float(ideal), share=float(rate / ideal),
         plane_away_beyond_program_ns=dict(mean=float(over.mean()), max=int(over.max())),
         write_latency_ns=dict(min=int(wait.min()), mean=float(wait.mean()), max=int(wait.max())), simulated_ns=int(dut.now.value))
    return rate / ideal, over.max()


@cocotb.test()
async def program(dut):
    """tPROG = 75 us: min(pages open, planes) x 4 KiB / tPROG within 3 %, planes away for 200 cycles more than that at most."""
    share, over = await stream(dut, "tPROG 75 us", 75000)
    assert share > 0.97 and over <= 200, (share, over)


@cocotb.test()
async def short(dut):
    """tPROG = 50 us, the shortest that counts."""
    share, over = await stream(dut, "tPROG 50 us", 50000)
    assert share > 0.97 and over <= 200, (share, over)


@cocotb.test()
async def beside_reads(dut):
    """The read path uses the planes, too: for 2.3 us on average, a quarter of the time."""
    share, over = await stream(dut, "tPROG 75 us, planes read 1/4 of the time", 75000, cfg_occ_pm=int(1000 * NP / 4 / 2300 / 1.0), cfg_occ_len=4600)
    assert share > 0.9 and over <= 200, (share, over)


@cocotb.test()
async def nothing_to_wait_for(dut):
    """Programs of 100 ns: what the logic can do by itself."""
    await stream(dut, "tPROG 0.1 us", 100)
