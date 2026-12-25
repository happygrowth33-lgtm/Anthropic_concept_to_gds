import random
import cocotb
from cocotb.triggers import FallingEdge, Timer

@cocotb.test()
async def anything(dut):
    """Random inputs; whoever compares stands beside the block (flow/gate_test.py --read)."""
    async def clock():
        while True: dut.clk.value = 0; await Timer(5, "ns"); dut.clk.value = 1; await Timer(5, "ns")
    cocotb.start_soon(clock()); dut.rst_n.value = 0; r = random.Random(1)
    for i in range(20000):
        await FallingEdge(dut.clk); dut.rst_n.value = i > 3 and i % 5000 > 2
        for n, w in (("go", 1), ("stop", 1), ("sel", 1), ("push", 1), ("pop", 1), ("cmd", 3), ("x", 16)): getattr(dut, n).value = r.getrandbits(w)
