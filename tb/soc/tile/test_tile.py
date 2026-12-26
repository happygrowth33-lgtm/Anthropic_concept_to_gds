"""One attention tile in the simulator: world.py around the RTL. What to run comes in the environment, see run.py."""
import json
import os
import time

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

import cases as C
import tile_ref as T
import world as W

E = os.environ
SHAPE, WHAT = E.get("SHAPE", "chip16"), E.get("WHAT", "mixed")
SEEDS = [int(s) for a in E.get("SEEDS", "1").split(",") for s in (range(int(a.split("-")[0]), int(a.split("-")[-1]) + 1))]


class Rig:
    def __init__(s, dut):
        s.dut, s.running = dut, False

    async def reset(s, me, g):
        d, z = s.dut, T.SHAPES[SHAPE]
        x, y = me.xy(z)
        d.x.value, d.y.value, d.die.value, d.in_ctl.value = x, y, me.die, 0
        d.rst_n.value = 0
        if not s.running:
            cocotb.start_soon(Clock(d.clk, 2, "ns").start())
            s.running = True
        for _ in range(int(g.integers(3, 12))):
            await RisingEdge(d.clk)
        await FallingEdge(d.clk)
        d.rst_n.value = 1

    async def play(s, w, most=10_000_000):
        """until everything has ended, then a while longer: nothing may come"""
        d = s.dut
        got, ctl, in_mo, in_so, mi_q, si_q, clk = d.got, d.in_ctl, d.in_mo, d.in_so, d.mi_q, d.si_q, d.clk
        edge, old, rest = FallingEdge(clk), None, 200
        try:
            while rest:
                await edge
                v = int(got.value)
                mo, so, a, b = w.cycle(int(mi_q.value) if v & 2 else None, int(si_q.value) if v & 1 else None)
                new = (mo is not None) << 3 | (so is not None) << 2 | a << 1 | b
                if new != old:
                    ctl.value = old = new
                if mo is not None: in_mo.value = mo
                if so is not None: in_so.value = so
                if w.finished: rest -= 1
                W.need(w.now < most, "too many cycles", w.state())
            w.end_check()
        except W.Fault as e:
            raise AssertionError(f"cycle {w.now}: {' | '.join(str(a) for a in e.args)}\n  {w.state()}") from None

    def counters(s): return {n: int(getattr(s.dut, n).value) for n in ("cycles", "beats", "first_beat", "last_beat", "pauses", "both_busy", "out_wait", "err")}


def report(**k): print("RESULT " + json.dumps(k), flush=True)


async def one(rig, m, seed, how, name, before=None, after=None):
    g = np.random.default_rng([seed, 3])
    await rig.reset(m.me, g)
    w = C.world(m, seed, **how)
    if before: before(w)
    t = time.time()
    await rig.play(w)
    n = rig.counters()
    want = sum(e.job.beats for e in m.entries if not e.job.idle)
    W.need(n["beats"] == want, "beats in the rows", n["beats"], want)
    W.need(bool(n["err"]) == any(e.job.error for e in m.entries), "error output", n["err"])
    if after: after(w, n)
    span = n["last_beat"] - n["first_beat"] + 1 if want else 0
    report(name=name, shape=SHAPE, seed=seed, tile=str(m.me), records=len(m.entries), idle=sum(e.job.idle for e in m.entries), cycles=w.now, beats=want, span=span, busy=round(want / span, 4) if span else 0, **w.stat, per_packet=round(w.stat["fields"] / max(1, w.stat["req"]), 2), seconds=round(time.time() - t, 1))
    return w, n


@cocotb.test()
async def tile(dut):
    rig = Rig(dut)
    for seed in SEEDS:
        g = np.random.default_rng([seed, 1])
        me = C.tile(SHAPE, g)
        how = E.get("HOW") or list(C.HOW)[seed % len(C.HOW)]
        n, most, blocks = int(E.get("RECORDS", "12")), int(E.get("MOST", "1200")), int(E.get("BLOCKS", "8"))
        dut._log.info(f"seed {seed}: {me}, {how}")
        if WHAT == "first":                                             # one matrix, nothing else
            m = C.Maker(SHAPE, me, seed)
            m.matrix(most=600, wait="none", kinds=("codes", "codes"))
        else:
            m = C.mixed(SHAPE, me, seed, n=n, most=most, blocks=blocks, only=WHAT if WHAT in ("mat", "att") else None)
        await one(rig, m, seed, C.HOW[how], f"{WHAT} {how}")
