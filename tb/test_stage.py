"""weight_stage alone (tb_stage.sv): reads of the ring against writes that still wait, and how long a slot number belongs to a part."""
import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles

REAL = "HBM_PARAMS" in os.environ                # started by tb/hbm/run.py: the real controller and its device models

# groups of a gate+up and of a down part on a channel, units, whether a scale serves 32 numbers, as tb/m4.py works them out
SHAPES = {"small": ((5, 3), (8, 5), 0), "qwen35": ((4, 8), (16, 4), 1), "m4": ((20, 14), (56, 40), 0),
          "v4flash": ((8, 8), (16, 8), 1), "glm5": ((8, 12), (24, 8), 1), "v41f": ((9, 10), (20, 9), 1)}


async def run(dut, shape, parts, late, hold_pm=0, hold=0, lat=100, seed=1):
    grps, units, s32 = SHAPES[shape]
    beats = [u * (17 if s32 else 9) for u in units]
    pad = [-g * b % 64 for g, b in zip(grps, beats)]
    dut.cfg_s32.value = s32
    dut.cfg_grps.value, dut.cfg_pad.value = grps[1] << 6 | grps[0], pad[1] << 6 | pad[0]
    dut.cfg_units.value = units[1] << 7 | units[0]
    dut.cfg_seed.value, dut.cfg_parts.value, dut.cfg_late.value = seed, parts, late
    dut.cfg_hold_pm.value, dut.cfg_hold.value, dut.cfg_lat.value = hold_pm, hold, lat
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    want = sum(grps[p % 2] for p in range(parts))
    for _ in range(4000):
        await ClockCycles(dut.clk, 500)
        if int(dut.groups.value) >= want:
            break
    await ClockCycles(dut.clk, 60)
    got = {k: int(getattr(dut, k).value) for k in ("cycles", "groups", "stored", "passed", "wrong", "renamed", "late_name", "shut_most", "shut_n", "shut_last", "shut_near")}
    dut._log.info(f"{shape}, {parts} parts, tokens up to {late} late, no writes for {hold} cycles, seed {seed}: {got}")
    assert got["groups"] == want, got
    return got


@cocotb.test(skip=REAL)
async def writes_held_back(dut):
    """The memory takes no write for a while and goes on with reads: the ring must still give back what was put into it."""
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    bad = []
    for shape, parts, late, holds in ("small", 400, 600, (0, 60, 90, 200)), ("qwen35", 200, 1500, (90, 200)):
        for hold in holds:
            got = await run(dut, shape, parts, late, hold_pm=20, hold=hold)
            if got["wrong"]:
                bad.append((shape, hold, got["wrong"], got["passed"]))
    assert not bad, f"shape, cycles without writes, wrong words, reads that passed their write: {bad}"


@cocotb.test(skip=REAL, expect_fail=True)
async def table_full(dut):
    """Known gap: with all slots in use a number changes hands while the last groups of the old part are still in the tile.

    The weights are right, but a client that names its results by the slot number gives them to the wrong expert.
    The expert engine (wip/expert_engine) lets a tag of its own travel with the weights and does not have this gap."""
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    got = await run(dut, "small", 100, 60000)
    if got["wrong"]:
        raise RuntimeError(f"wrong weights, this is not the known gap: {got}")
    assert got["renamed"] == 0 and got["late_name"] == 0, got


@cocotb.test(skip=not REAL)
async def real_controller(dut):
    """The same question to the real controller, with attention traffic beside the ring (k_load, k_share)."""
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    env = os.environ.get
    bad = []
    for seed in range(1, int(env("SEEDS", 1)) + 1):
        got = await run(dut, env("SHAPE", "small"), int(env("PARTS", 400)), int(env("LATE", 600)), seed=seed)
        if got["wrong"]:
            bad.append((seed, got["wrong"], got["passed"]))
    assert not bad, f"seed, wrong words, reads that passed their write: {bad}"
