"""Check both controller meshes before waiting for flash programming."""
import os
from pathlib import Path

import cocotb
from cocotb.triggers import Timer, gather

import mini_ctl
from bench import Bench
from packets import Pkt


@cocotb.test(timeout_time=1000, timeout_unit="ns")
async def mesh_startup(dut):
    seed = int(os.environ["MINI_SEED"])
    fw = Path(os.environ["FW"])
    dut.cpu0.rst_n.value = dut.cpu1.rst_n.value = 0
    await Timer(6, "ns")

    async def check(cpu, die):
        bench = Bench(cpu, seed)
        await bench.start(mini_ctl.virt.hexwords(fw / "rom.hex"), (fw / "ctl.bin").read_bytes(), strap=1, die=die)
        await Timer(140, "ns")
        # Send one reply from each HBM port. Generation 1 cannot fill the
        # controller's reset generation 0 cache. mini_mesh checks the payload.
        for x in (1, 2):
            packet = Pkt("HRD", addr=0x400 + x - 1, xm=1, ym=8, data=0x1234 + x)
            bench.send(packet, wait=0, source=(x, 0))
            await Timer(200, "ns")
            got = int(cpu.mesh_received.value)
            assert got == x and int(cpu.mesh_idle.value), (die, x, got)
            assert int(cpu.in_n.value) == int(cpu.in_all.value) == x
        bench.check()

    await gather(check(dut.cpu0, 0), check(dut.cpu1, 1))
    dut._log.info(f"MESH_STARTUP seed={seed} controllers=2 replies=4 PASS")
