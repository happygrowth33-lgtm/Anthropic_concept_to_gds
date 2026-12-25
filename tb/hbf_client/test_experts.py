"""Experts of full size, layer after layer, from the real HBF channel into the real slice. Every result is compared.

The case comes from run.py: MODEL, TR, ATT, STAGE, LAYERS, EXPERTS, KINDS, TOK, RING, HRATE, RBER, SHIFT, MIN_GBS.
"""
import json

import cocotb
import m4
from npu import CASE, LINK, PAGES, PARAMS, SIDE, WORK, Npu, each

C = CASE.get


@cocotb.test()
async def experts(dut):
    npu, host, rows = Npu(dut), None, []
    for _ in each():
        layers, n, kinds = int(C("LAYERS", 4)), int(C("EXPERTS", 8)), int(C("KINDS", 2))
        att, stage, tr, rber = float(C("ATT", 0)), int(C("STAGE", 1)), int(C("TR", 2000)), float(C("RBER", 0))
        layer_ns = n * PAGES * 4096 / LINK              # what the link needs for one layer
        words = 1 << PARAMS["HA_W"]
        if float(C("RING", 0)):
            words = min(words, round(float(C("RING")) * layer_ns * LINK / 256))
        cfg = dict(cfg_tr=tr, cfg_stage=stage, cfg_ring=words, cfg_hrate=int(C("HRATE", 205)), cfg_att=round(att * layer_ns), cfg_kinds=kinds,
                   cfg_rber=round(rber * 2**32), cfg_shift_pm=int(C("SHIFT", 0)), cfg_tok=int(C("TOK", min(4, PARAMS["ROWS"]))))
        if not rows:
            await npu.start(**cfg)
            await npu.load_x()
            if SIDE == "chan":                          # start-up, load through the write path; then everything as the firmware leaves it
                from port import channel
                host = await channel(npu, int(C("IMAGES", 1)), retry_host=int(C("RETRY_HOST", 0)))
        else:
            await npu.again()
            await npu.set(**cfg)
        ran = await npu.stream(layers, n)
        got = await npu.measure()
        row = dict(case=f"{m4.MODEL}_tr{tr}_att{att:g}_stage{stage}", hbf=SIDE, model=m4.MODEL, planes=4 << PARAMS["BANK_LG"], tr_ns=tr, att=att, stage=stage,
                   layers=layers, experts=n, kinds=kinds, layer_us=round(layer_ns / 1000, 1), ring_mb=round(words * 256 / 1e6, 2), hbm_gbs=int(C("HRATE", 205)),
                   rber=rber, shift_pm=int(C("SHIFT", 0)), **got, staged_share=round(int(dut.n_hw.value) * 256 / (ran["pages"] * 4096), 4), finish_us=ran["finish_us"])
        row["results"] = npu.results(layers, n, kinds)
        if host:
            row["host"], row["log"] = host.story, [e[1:4] for e in await host.errors()]
        row["trace_gbs"] = [int(ln.split()[1]) for ln in npu.new("trace.log")]
        rows.append(row)
        (WORK / "row.json").write_text(json.dumps(rows))
        dut._log.info("ROW " + " ".join(f"{k}={v}" for k, v in row.items() if k != "trace_gbs"))
        assert row["lost"] == 0 and int(dut.n_fatal.value) == 0
        assert row["pages"] == ran["pages"]
        assert row["gbs"] >= float(C("MIN_GBS", 0)), f"{row['gbs']} GB/s"
