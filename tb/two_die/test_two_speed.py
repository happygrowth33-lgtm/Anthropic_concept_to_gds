"""How fast the weights come through both dies, with the timing of the product: 128 planes, 2,000 ns for a page, experts of real size.

The load, the engine and the measure are those of tb/engine/test_speed.py, which has a model with a fixed latency in the place of the link and the base die;
its settings MODEL, EXPERTS, LAYERS, SKIP ... count here as well. The core dies are full from the start, with a copy of the block tables as an orderly stop leaves
it (run.py, full_flash), every 16,384 words the same again: writing some ten thousand pages would take longer than reading them. Every word is compared on its
way from the lanes to the tiles."""
import json
import os
from pathlib import Path

import cocotb
import test_speed as eng
from cocotb.triggers import Timer
from cocotb.utils import get_sim_time

from two import NCH, STATUS, WORK, Two

E = os.environ.get
SKIP, LAYERS = eng.SKIP, eng.LAYERS
MISSING = ("cfg_tr", "cfg_lat", "cfg_rate", "cfg_retry_pm", "cfg_stall_pm")         # of the model that stands in the place of both dies there


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def speed(dut):
    t = Two(dut)
    await t.begin(f_full=1, f_tr=int(E("BOOT_TR", 200)), w_trdy_pm=int(E("TRDY", 0)), f_rber=int(float(E("RBER", 0)) * 2**32))
    for c in t.all:
        (WORK / f"flash{c}.hex").symlink_to(WORK / "mem.hex")                       # what the lanes have to deliver
    plain, marks = eng.step, []

    async def step(d, **values):
        """test_speed.py begins with a reset of the engine and starts layers after it: in between both dies are switched on."""
        if values == {"rst_n": 1}:
            layers = int(d.cfg_layers.value)
            d.cfg_layers.value = 0          # no layer before both dies are up: a page that is ordered while the own end of the link is in reset is lost without an error
            await t.cold_start()
            how = [s >> 10 & 7 for s in await t.every(lambda c: t.rd(c, STATUS))]
            assert how == [3] * NCH, f"the base die has not kept the contents of the core dies: {how}"
            t.turn("img_load")
            dut.f_tr.value = int(E("TR", 2000))
            await Timer(1, "us")
            d.cfg_layers.value = layers
            return
        if values.get("start"):
            marks.append((get_sim_time("ns"), [t.get("n_words", c) for c in t.all], [[int(dut.n_flits.value) >> 32 * (2 * c + i) & 0xFFFFFFFF for i in range(2)] for c in t.all]))
        await plain(d, **{k: v for k, v in values.items() if k not in MISSING and not (k == "rst_n" and v == 0)})

    class Running:                                                                  # clk is made in the bench
        def done(self):
            return False
    eng.step, eng.clock = step, Running()
    out, os.environ["RESULTS"] = os.environ["RESULTS"], "."                     # not over the number without a link in results/engine_speed.json
    try:
        for route in E("ROUTE", "even").split(","):
            await eng.run(dut, route)
    finally:
        eng.step, os.environ["RESULTS"] = plain, out
    for r in json.loads(Path("engine_speed.json").read_text()):
        t.log(f"{r['model']}, {r['experts']} experts here, {r['route']}: {r['useful_gbs']} GB/s useful per channel, {r['measured_layer_us']} us per layer, {r['layer_us']} us by calculation")
    end = (get_sim_time("ns"), [t.get("n_words", c) for c in t.all])
    for c in t.all:
        a = marks[SKIP] if len(marks) > SKIP else marks[0]
        t.log(f"channel {c}: {64 * (end[1][c] - a[1][c]) / (end[0] - a[0]):.1f} GB/s from the lanes between the start of layer {SKIP} and the end of layer {LAYERS - 1}; "
              f"{end[1][c]} words, wrong {t.get('n_wrong', c)}, lost pages {t.get('n_lost', c)}, cells corrected in {t.get('n_fixed', c)} words, {t.get('senses', c)} pages sensed")
    assert t.get("n_wrong") == 0 and t.get("n_lost") == 0 and t.get("slips") == 0
    assert all(end[1]) and NCH == 2
