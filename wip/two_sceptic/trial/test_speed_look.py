"""The speed run with a look at the counters every 2 us, and at all registers when nothing moves any more.
LATE=1: the engine gets its layers only when both dies are up and the channels are open, as firmware would do it (and as the small tests do);
LATE=0: as in test_two_speed.py, the layers are ordered while the compute die leaves its reset, some 240 us before the base die is ready."""
import json
import os
from pathlib import Path

import cocotb
import test_speed as eng
from cocotb.triggers import Timer
from cocotb.utils import get_sim_time

from two import BUCC, BUCSTS, CTL, ISTAT, LINK, NCH, NERR, RDCFG, STAT, STATUS, WORK, Two

E = os.environ.get
SKIP, LAYERS, LATE = eng.SKIP, eng.LAYERS, int(E("LATE", 1))
MISSING = ("cfg_tr", "cfg_lat", "cfg_rate", "cfg_retry_pm", "cfg_stall_pm")


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def speed(dut):
    t = Two(dut)
    await t.begin(f_full=1, f_tr=int(E("BOOT_TR", 200)), w_trdy_pm=int(E("TRDY", 0)), f_rber=int(float(E("RBER", 0)) * 2**32))
    for c in t.all:
        (WORK / f"flash{c}.hex").symlink_to(WORK / "mem.hex")
    plain, marks = eng.step, []
    ns = lambda: get_sim_time("ns")

    def line():
        g = lambda n: [t.get(n, c) for c in t.all]
        return (f"words {g('n_words')} of {[64 * x for x in g('n_orders')]} wrong {g('n_wrong')} lost {g('n_lost')} refresh {g('n_refresh')} senses {g('senses')} "
                f"fixed {g('n_fixed')} uecc {g('n_uecc')} flits {[[int(dut.n_flits.value) >> 32 * (2 * c + i) & 0xFFFFFFFF for i in range(2)] for c in t.all]} "
                f"hw {t.get('n_hw')} hr {t.get('n_hr')} live {t.get('n_live')} back {t.get('n_back')} sum {t.get('n_sum')} done {t.get('n_done')} as {t.get('n_as')} "
                f"ring {t.get('m_ring')} lots {t.get('m_lots')} rows {t.get('m_rows')}")

    async def watch():
        last = None
        while True:
            await Timer(2000, "ns")
            s = line()
            if s != last:
                t.log(f"LOOK {ns():.0f} {s}")
                last = s

    async def step(d, **values):
        if values == {"rst_n": 1}:
            layers = int(d.cfg_layers.value)
            if LATE:
                d.cfg_layers.value = 0
            await t.cold_start(npu_first=bool(int(E("FIRST", 1))))
            how = [s >> 10 & 7 for s in await t.every(lambda c: t.rd(c, STATUS))]
            assert how == [3] * NCH, f"the base die has not kept the contents of the core dies: {how}"
            t.turn("img_load")
            dut.f_tr.value = int(E("TR", 2000))
            await Timer(1, "us")
            t.log(f"LOOK {ns():.0f} before the layers: {line()}")
            d.cfg_layers.value = layers
            cocotb.start_soon(watch())
            return
        if values.get("start"):
            marks.append((ns(), [t.get("n_words", c) for c in t.all]))
        await plain(d, **{k: v for k, v in values.items() if k not in MISSING and not (k == "rst_n" and v == 0)})

    class Running:
        def done(self):
            return False
    eng.step, eng.clock = step, Running()
    out, os.environ["RESULTS"] = os.environ["RESULTS"], "."
    try:
        for route in E("ROUTE", "even").split(","):
            await eng.run(dut, route)
    except AssertionError as e:
        t.log(f"STUCK {ns():.0f}: {e}".replace("\n", " "))
        t.log(f"at the end: {line()}")
        for c in t.all:
            t.log(f"channel {c}: STAT {await t.reg(c, STAT):#x} CTL {await t.reg(c, CTL):#x} compute die {await t.counters(c)}")
            t.log(f"channel {c}: BUCC {await t.rd(c, BUCC):#x} BUCSTS {await t.rd(c, BUCSTS):#x} STATUS {await t.rd(c, STATUS):#x} ISTAT {await t.rd(c, ISTAT):#x} NERR {await t.rd(c, NERR):#x} "
                  f"RDCFG {await t.rd(c, RDCFG):#x} link of the base die {[hex(await t.rd(c, LINK + 4 * k, mmio=0)) for k in range(8)]}")
        raise
    finally:
        eng.step, os.environ["RESULTS"] = plain, out
    for r in json.loads(Path("engine_speed.json").read_text()):
        t.log(f"SPEED {r}")
    end = (ns(), [t.get("n_words", c) for c in t.all])
    for c in t.all:
        a = marks[SKIP] if len(marks) > SKIP else marks[0]
        t.log(f"channel {c}: {64 * (end[1][c] - a[1][c]) / (end[0] - a[0]):.1f} GB/s from the lanes between the start of layer {SKIP} and the end of layer {LAYERS - 1}; {line()}")
    assert t.get("n_wrong") == 0 and t.get("n_lost") == 0 and t.get("slips") == 0
