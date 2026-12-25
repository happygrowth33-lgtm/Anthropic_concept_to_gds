"""Time from an accepted read command to its data in an idle channel -> results/hbf_read_latency.json."""
import json
import os
from pathlib import Path

import cocotb
from test_hbf_read import NP, PL_LG, TDL, Bench, adr, page_of

OUT = Path(os.environ["RESULTS"]) / "hbf_read_latency.json"
TR = 2000


@cocotb.test()
async def latency(dut):
    """One command at a time, 24 pages in different planes and ports."""
    rows = []
    for mode, retry_host in (("host retries", 1), ("base die retries", 0)):
        for kind, ln in (("4 KiB burst", 63), ("64 byte read", 0)):
            b = await Bench(dut, cfg_tr=TR, cfg_retry_host=retry_host).start()
            new, hit = [], []
            for i in range(24):
                pg = page_of(b.rng.randrange(NP), 100 + i)
                p, beat = b.rng.randrange(4), 0 if ln else b.rng.randrange(64)
                await b.play([(p, b.rng.randrange(9), i, adr(pg, beat), ln, 0)])
                await b.play([(p, b.rng.randrange(9), 100 + i, adr(pg, beat), ln, 0)])
            c = b.check(shared=True)
            assert c.stat["senses"] == 24
            for x in c.log.cmds:
                (hit if x.id >= 100 else new).append((x.beats[0][0] - x.t, x.beats[-1][0] - x.t))
            for name, data, tr in (("from the array", new, TR), ("page is in a buffer", hit, 0)):
                f, la = [x[0] - tr for x in data], [x[1] - tr for x in data]
                rows.append(dict(read=kind, case=name, retry=mode, planes=NP, tdl_ns=TDL, tr_ns=tr,
                                 first_beat_ns=[min(f), max(f)], last_beat_ns=[min(la), max(la)],
                                 meaning="cycles of 1 ns from AR accepted to the beat, without tR, smallest and largest of 24"))
                dut._log.info(f"LATENCY {rows[-1]}")
    if PL_LG == 7:
        for r in rows:
            r["command"] = "python tb/hbf/run.py latency PL_LG=7"
        OUT.write_text("[\n" + ",\n".join(" " + json.dumps(r) for r in rows) + "\n]\n")
    worst = max(r["last_beat_ns"][1] for r in rows if r["case"] == "from the array" and r["read"] == "4 KiB burst")
    assert worst < 150, worst
