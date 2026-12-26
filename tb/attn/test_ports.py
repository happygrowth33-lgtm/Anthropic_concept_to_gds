"""Cycles that the tile needs for an output of a short matrix product, with the result ports it is built with."""
import json, os
from pathlib import Path
import cocotb, numpy as np, ref
from bench import ROWS, Bench
LAT = (100, 180)


@cocotb.test()
async def result_ports(dut):
    p = dict(x.split("=") for x in os.environ["HBF_PARAMS"].split(",") if x)
    nr, rows = int(p.get("NR", 64)), []
    for n in (64, 256, 512, 1024, 2048, 4096, 4864, 7168):
        outs = 40
        b = Bench(dut, 2, lat=LAT)
        await b.start()
        x, w = np.random.default_rng([7, n]).choice(ref.CODES, (ROWS, n)), np.random.default_rng([8, n]).choice(ref.CODES, (outs, n))
        b.load(0, x)
        b.matmul(w, x, 0, None, load=False)
        await b.run(400000)
        exact = b.check()[0]
        beats, first, last = (int(s.value) for s in (dut.n_beat, dut.c_first, dut.c_last))
        each = (last - first + 1 - n // 64) / (outs - 1)
        rows.append(dict(rows=ROWS, rows_per_port=nr, ports=ROWS // nr, inputs=n, beats_per_output=n // 64, outputs=outs, cycles_per_output=round(each, 2), sums_exact=exact))
        dut._log.info("PORTS " + json.dumps(rows[-1]))
    out = Path(os.environ["RESULTS"]) / f"ports_{ROWS // nr}.json"
    out.write_text(json.dumps(rows, indent=1) + "\n")
