"""Replay both arithmetic slices with live data before starting long runs."""
import os
import cocotb
from cocotb.task import bridge
from cocotb.triggers import Timer

from check_kernels import verify
from clocked import Clocked


@cocotb.test(timeout_time=4_000_000, timeout_unit="ns")
async def clocked_arithmetic(dut):
    model = os.environ["PACKAGE_MODEL"]
    seed, waves = (int(os.environ[k]) for k in ("MINI_SEED", "WAVES"))
    await Timer(200, "ns")
    jobs = Clocked(dut.hub)
    await jobs.forward((1 << 633) | 0xabcdef)

    await bridge(verify)(jobs, model, waves, seed)
    jobs.check(dut._log, model)
    dut._log.info(f"COMPUTE model={model} seed={seed} waves={waves} PASS")
