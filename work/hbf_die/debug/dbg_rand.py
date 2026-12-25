import cocotb
from cocotb.triggers import Timer, ValueChange
from cocotb.utils import get_sim_time
import test_die
from host import *

@cocotb.test()
async def test_random(dut):
    async def watch(name):
        s = getattr(dut, name)
        while True:
            await ValueChange(s)
            dut._log.info(f"   {get_sim_time('ns'):.2f} {name} {s.value}")
    for n in ("resetsb_n", "resetbd_n", "vdd_ok", "por_n", "phy_sb_rst_n", "phy_mb_rst_n"):
        cocotb.start_soon(watch(n))
    # the seeds of the test under its own name
    import hashlib, os, random
    h = hashlib.sha1("test_die.test_random".encode())
    s = int(os.environ["COCOTB_RANDOM_SEED"]) + int(h.hexdigest(), 16)
    random.seed(s); cocotb.RANDOM_SEED = s
    f = test_die.test_random
    await getattr(f, "func", f)(dut)
