"""How every simulation in this folder starts."""
from cocotb.clock import Clock
from cocotb.triggers import Timer

clock = None


async def power_up(clk, *resets):
    """Registers hold random contents at first (run.py). Every reset falls once before the first clock edge: on silicon it works without
    a clock, but one that is low from the beginning has no edge for the simulator, and the memories would see the random contents."""
    global clock
    if clock:                                   # a test may start several times
        clock.stop()
    clk.value = 0
    for r in resets:
        r.value = 1
    await Timer(1, "ns")
    for r in resets:
        r.value = 0
    await Timer(1, "ns")
    clock = Clock(clk, 1, "ns")
    clock.start()
    await Timer(5, "ns")
