"""Replay both arithmetic slices with live data before starting long runs."""
import os
import cocotb
from cocotb.task import bridge
from cocotb.triggers import Timer

from check_kernels import WriteMismatch, verify
from clocked import Clocked


class BadResult(Clocked):
    injected = None

    async def exchange(self, die, op, args, data, nbytes):
        result = await super().exchange(die, op, args, data, nbytes)
        if self.injected is None and die == 1 and op == 2:
            # Flip the sign of one FP8 lane after receipt over the wide bridge.
            self.injected = self.play.step, self.play.no, self.play.at
            result = bytes([result[0] ^ 0x80]) + result[1:]
        return result


@cocotb.test(timeout_time=4_000_000, timeout_unit="ns")
async def clocked_arithmetic(dut):
    model = os.environ["PACKAGE_MODEL"]
    seed, waves = (int(os.environ[k]) for k in ("MINI_SEED", "WAVES"))
    await Timer(200, "ns")
    negative = os.environ.get("BAD_RESULT") == "1"
    jobs = (BadResult if negative else Clocked)(dut.hub)
    await jobs.forward((1 << 633) | 0xabcdef)

    try:
        await bridge(verify)(jobs, model, waves, seed)
    except WriteMismatch as error:
        if not negative:
            raise
        assert jobs.injected == error.location[:3], (jobs.injected, error.location)
        delta = error.delta.tobytes()
        assert delta == b"\x80" + bytes(len(delta)-1)
        dut._log.info(f"Detected injected FP8 sign bit at {error.location}")
    else:
        assert not negative, "corrupted remote result escaped the write checker"
    jobs.check(dut._log, model)
    marker = "BAD_RESULT_REJECTED" if negative else "COMPUTE"
    dut._log.info(f"{marker} model={model} seed={seed} waves={waves} PASS")
