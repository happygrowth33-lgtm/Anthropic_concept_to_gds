"""How much one complete channel delivers if the link takes more than the 192 bytes per ns of the specification -> results/hbf_top_widths.json.

A file of its own beside test_hbf_rate.py, so that the stored rates stay results of today's sources. docs/bus_widths.md shows the rates; they are kept in
results/bus_widths.json (base_die), one row for each rate of the link.
"""
import os
from pathlib import Path

import cocotb

import test_hbf_rate as bench
from host import NP

bench.OUT = Path(os.environ["RESULTS"]) / "hbf_top_widths.json"


@cocotb.test()
async def widths(dut):
    """The same reads at several rates of the link; 0: no limit but the ports."""
    h, pages = await bench.filled(dut)
    for link in (192, 219, 256, 0):
        for kind in ("stripe", "runs"):
            await h.set(cfg_rate=link, cfg_r_cmds=bench.OPEN)
            reads = bench.order(h, kind, pages)
            s0 = int(dut.senses.value)
            await h.play(reads)
            senses = int(dut.senses.value) - s0
            gbs, window = bench.rate(bench.reads_done(h))
            await h.check()
            bench.note(name=f"width {kind}, link {link or 'without limit'}", gbs=round(gbs, 1), planes_give=round(NP * 4096 / bench.TR, 1),
                       open_reads_per_port=bench.OPEN, pages=len({c.addr >> 12 for c in reads}), reads=len(reads), senses=senses, window_ns=window)
