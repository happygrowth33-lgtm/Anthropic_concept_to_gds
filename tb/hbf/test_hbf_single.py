"""64 single reads of 64 bytes per page instead of bursts, 16,384 commands outstanding per channel
(slots = 256 pages); measured like tb/test_bandwidth.py. TR=<ns,ns,...> sets the array read times."""
import os

import cocotb
from test_bandwidth import measure


def make(tr):
    async def t(dut):
        await measure(dut, tr, "stripe", burst=0)
    t.__name__ = t.__qualname__ = f"bw_single_reads_{tr}"
    return cocotb.test()(t)


for _tr in map(int, os.environ.get("TR", "1000,2000").split(",")):
    globals()[f"bw_single_reads_{_tr}"] = make(_tr)
