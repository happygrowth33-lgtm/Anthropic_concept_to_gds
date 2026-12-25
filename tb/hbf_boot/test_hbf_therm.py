"""hbf_therm: states and arithmetic against a reference written from 9.2 and the formulas in the header; closed loop
with a thermal model of the stack."""
import json
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer

NORMAL, LIGHT, SEVERE, SHUT = range(4)
FULL = 65535
NCH = int(dict(p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p).get("NCH", 16))


def tttemp(rtt, ltt, stt, light=1, severe=1):
    """Thresholds in C."""
    v = [round((x - 60) * 2) for x in (rtt, ltt, stt)]
    return severe << 23 | v[2] << 16 | light << 15 | v[1] << 8 | v[0]


# The stack of arXiv 2608.11668 as read in the brief: 65.5 W at 85 C, of which 59.9 W are reads at 8 pJ/bit; coolant 40 C and the
# heat capacity (16 dies of 10.975 x 16 x 0.775 mm3 in all, 1.63 J/cm3K) are assumptions
STATIC, RES, CAP, COOL = 5.6, 45 / 65.5, 0.222, 40.0
PAGE_PJ = 4096 * 8 * 8
WANT_PS = 4096 * 1000 // 192
DEF = dict(ch_rst_n=(1 << NCH) - 1, cold=1, armed=1, cfg_plant=0, tj_in=0, cfg_dt_ns=1000, cfg_cool_mc=round(COOL * 1000), cfg_res_uk=round(RES * 1e6),
           cfg_cap_uj=round(CAP * 1e6), cfg_static_mw=round(STATIC * 1000), cfg_page_pj=PAGE_PJ, cfg_want_ps=WANT_PS, cfg_sensor=100,
           cfg_start_mc=40000, cfg_tttemp=tttemp(82, 85, 100), cfg_period=100, cfg_shut=210, cfg_step=83, cfg_prop=173, cfg_max_prog=64,
           cfg_gap_min=21, cfg_gap_max=1024, ces_clr=0, he_ready=1, clear=0)


async def start(dut, **cfg):
    for k, v in {**DEF, **cfg}.items():
        getattr(dut, k).value = v
    dut.rst_n.value = 1
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    await tick(dut, 5)
    dut.rst_n.value = 1


async def tick(dut, n=1):
    if n > 20:                                  # most of the way in one step, then to the edge
        await Timer(1000 * n - 750, "ps")
        n = 1
    for _ in range(n):
        await FallingEdge(dut.clk)


def next_state(s, tj, cfg):
    """Table 34, figure 36 and its text."""
    t = cfg["cfg_tttemp"]
    stt, ltt, rtt = (120 + (t >> k & 127) for k in (16, 8, 0))
    severe_on, light_on = t >> 23 & 1, t >> 15 & 1
    if s == SHUT or cfg["cfg_shut"] and tj >= cfg["cfg_shut"]:
        return SHUT
    if s in (NORMAL, LIGHT):
        if severe_on and tj >= stt:
            return SEVERE
        if s == NORMAL:
            return LIGHT if light_on and tj >= ltt else NORMAL
        return NORMAL if not light_on or tj <= rtt and tj < ltt else LIGHT
    if severe_on and (tj >= stt or (tj >= ltt if light_on else tj > rtt)):
        return SEVERE
    return LIGHT if light_on else NORMAL


@cocotb.test()
async def states(dut):
    """Random thresholds and temperatures, slow log, resets with and without loss of power."""
    rng = random.Random(1)
    seen = set()
    await start(dut)
    for _ in range(60):
        cfg = {"cfg_tttemp": rng.randrange(128) << 16 | rng.randrange(128) << 8 | rng.randrange(128) | rng.choice((0x808000, 0x808000, 0x8000, 0x800000, 0)),
               "cfg_shut": rng.choice((0, 210, 230, 250))}
        if rng.random() < 0.7:                  # thresholds in the right order
            r, l, s = sorted(rng.sample(range(128), 3))
            cfg["cfg_tttemp"] = cfg["cfg_tttemp"] & 0x808000 | s << 16 | l << 8 | r
        for k, v in cfg.items():
            getattr(dut, k).value = v
        dut.armed.value = armed = int(rng.random() < 0.6)   # it counts from its first 1 on, whatever it does later
        dut.cold.value = cold = rng.randrange(2)
        was = int(dut.ces.value) & 1
        dut.tj_in.value = 100
        dut.rst_n.value = 0
        await tick(dut, 3)
        dut.rst_n.value = 1
        s, tj, ces, told, temps = NORMAL, 100, 0 if cold else was, [(NORMAL, 100)], [100]
        await tick(dut, 10)

        async def log():
            while True:                         # taken with the next rising edge
                if int(dut.he_valid.value) and int(dut.he_ready.value):
                    e = int(dut.he_event.value)
                    assert e >> 40 == 7 and e >> 8 & 0xFFFFFFF == 0, hex(e)
                    told.append((e >> 36 & 15, e & 0xFF))
                await FallingEdge(dut.clk)
                await Timer(250, "ps")          # he_ready changes at the falling edge
        logger = cocotb.start_soon(log())
        assert int(dut.ces.value) == ces * ((1 << NCH) - 1), "the sticky bit"
        for _ in range(40):
            tj = min(255, max(100, tj + rng.randrange(-30, 34)))
            temps.append(tj)
            dut.tj_in.value = tj
            dut.he_ready.value = ready = rng.randrange(2)
            clr = rng.random() < 0.2
            now = int(rng.random() < 0.1)
            dut.armed.value = now
            dut.ces_clr.value = int(clr)
            await tick(dut, 1)
            dut.ces_clr.value = 0
            if clr and not (armed and s in (SEVERE, SHUT)):
                ces = 0
            armed |= now
            old, end = s, None
            for _ in range(4):                  # it settles within a few steps
                s, end = next_state(s, tj, cfg), s
            assert s == end
            seen.add((old, s))
            await tick(dut, 14)
            if ready:
                assert told[-1][0] == s and told[-1][1] in temps, (told[-3:], temps[-3:], s)
            ces |= int(armed and s in (SEVERE, SHUT))
            got = tuple(int(getattr(dut, k).value) & 1 for k in ("light", "severe", "cattrip", "shutdown", "ces"))
            assert got == (s == LIGHT, s >= SEVERE, armed and s >= SEVERE, s == SHUT, ces), (got, s, tj, hex(cfg["cfg_tttemp"]))
            assert int(dut.st_tj.value) == tj
            assert (int(dut.thr_gap.value) == 0 and int(dut.thr_max_prog.value) == 64) or s != NORMAL
        assert all(a[0] != b[0] for a, b in zip(told, told[1:])), told
        logger.cancel()
    dut._log.info(f"state changes seen: {sorted(seen)}")
    assert {(0, 1), (1, 0), (1, 2), (2, 1), (2, 3), (0, 2), (1, 3), (2, 0)} <= seen


@cocotb.test()
async def arithmetic(dut):
    """Sum, share, gap and number of programs after every period, for random registers and temperatures."""
    rng = random.Random(2)
    steps = 0
    await start(dut)
    for _ in range(25):
        cfg = dict(cfg_step=rng.choice((0, 1, 83, rng.randrange(256))), cfg_prop=rng.choice((0, 173, rng.randrange(256))), cfg_max_prog=rng.choice((0, 1, 64, 255)),
                   cfg_gap_min=rng.choice((21, 1, 100, 65535)), cfg_gap_max=rng.choice((1024, 65535, 200)), cfg_period=rng.randrange(64, 90))
        for k, v in cfg.items():
            getattr(dut, k).value = v
        ltt = 170
        dut.tj_in.value = 100
        dut.rst_n.value = 0
        await tick(dut, 3)
        dut.rst_n.value = 1
        await tick(dut, 10)
        assert int(dut.st_share.value) == FULL
        total, tj = FULL, ltt
        dut.tj_in.value = tj
        while not int(dut.light.value) & 1:
            await tick(dut)
        for k in range(60):
            e = tj - ltt
            total = min(FULL, max(0, total + (FULL - total >> 9) - cfg["cfg_step"] * e))
            share = min(FULL, max(0, total - 64 * cfg["cfg_prop"] * e))
            gap = min(cfg["cfg_gap_max"], (cfg["cfg_gap_min"] << 16) // share if share else 1 << 32)
            prog = min(cfg["cfg_max_prog"], max(1, cfg["cfg_max_prog"] * (share + 1) >> 16))
            await tick(dut, cfg["cfg_period"] - 10)
            got = tuple(int(getattr(dut, s).value) for s in ("st_share", "thr_gap", "thr_max_prog"))
            assert got == (share, gap, prog), (k, e, got, (share, gap, prog), cfg)
            tj = min(190, max(165, tj + rng.randrange(-3, 4)))      # above RTT, below STT
            dut.tj_in.value = tj
            await tick(dut, 10)
            steps += 1
    dut._log.info(f"{steps} steps of the controller compared")


@cocotb.test()
async def periods(dut):
    """Every value of THPER from 0 on regulates: a step every so many cycles, but none begins while one is under way."""
    await start(dut, cfg_step=1, cfg_prop=0)
    for period in (0, 1, 2, 7, 39, 40, 41, 64, 100, 1000):
        dut.cfg_period.value = period
        dut.tj_in.value = 100
        await tick(dut, 60)
        assert int(dut.st_share.value) == FULL
        dut.tj_in.value = 171                   # one step of temperature above LTT: the share falls by one every time
        last, times = FULL, []
        for t in range(12 * max(period, 80)):
            await tick(dut)
            now = int(dut.st_share.value)
            if now != last:
                assert now == last - 1
                last = now
                times.append(t)
        want = 40 if period == 0 else period * -(-40 // period)
        gaps = {b - a for a, b in zip(times, times[1:])}
        assert len(times) >= 10 and gaps == {want}, (period, len(times), gaps, want)


class Loop:
    def __init__(self, dut):
        self.d = dut

    async def run(self, ms, clear=True):
        """`ms` milliseconds of the stack; what happened."""
        d = self.d
        if clear:
            d.clear.value = 1
            await tick(d, 2)
            d.clear.value = 0
        await tick(d, 3)
        p0 = int(d.pages_m.value)
        dt = int(d.cfg_dt_ns.value)
        await tick(d, max(21, round(ms * 1e6 / dt)))
        f = {k: int(getattr(d, k).value) for k in ("temp_mc", "temp_min", "temp_max", "share_min", "share_max", "light", "severe", "cattrip", "shutdown", "ces")}
        return dict(rate_tb_s=round((int(d.pages_m.value) - p0) / 1000 * 4096 / (ms * 1e-3) / 1e12, 4), end_c=f["temp_mc"] / 1000,
                    min_c=f["temp_min"] / 1000, max_c=f["temp_max"] / 1000, share_min=round(f["share_min"] / FULL, 3),
                    share_max=round(f["share_max"] / FULL, 3), light=f["light"] & 1, severe=f["severe"] & 1, cattrip=f["cattrip"] & 1,
                    shutdown=f["shutdown"] & 1, ces=f["ces"] & 1)


def save(name, row):
    path = f"{os.environ['RESULTS']}/hbf_boot_therm.json"
    rows = {}
    if os.path.exists(path):
        with open(path) as f:
            rows = json.load(f)
    rows[name] = row
    with open(path, "w") as f:
        f.write("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n")


@cocotb.test()
async def closed_loop(dut):
    """Heat-up from 40 C at 3.072 TB/s wanted, steady state, cool-down, again, failing cooling up to the shutdown."""
    await start(dut, cfg_plant=1)
    s, out = Loop(dut), {}
    t = 0.0
    while not int(dut.light.value) & 1:
        await s.run(1, clear=False)
        t += 1
        assert t < 1000
    out["heat_up"] = dict(ms_from_40_c_to_ltt=t)
    out["first_100_ms_of_light"] = await s.run(100)
    out["settling"] = await s.run(400)
    out["steady"] = await s.run(500)
    dut._log.info(json.dumps(out))
    st = out["steady"]
    assert st["light"] and not st["severe"] and not st["ces"] and out["first_100_ms_of_light"]["max_c"] < 100
    ceiling = (45 / RES - STATIC) / (PAGE_PJ * 1e-12) * 4096 / 1e12
    assert abs(st["rate_tb_s"] / ceiling - 1) < 0.05, (st, ceiling)
    dut.cfg_want_ps.value = WANT_PS * 8                             # an eighth of the traffic: back to normal
    out["little_traffic"] = await s.run(600)
    assert not out["little_traffic"]["light"] and int(dut.thr_gap.value) == 0
    dut.cfg_want_ps.value = WANT_PS
    out["full_again"] = await s.run(300)
    out["full_again_steady"] = await s.run(300)
    assert out["full_again"]["light"] and out["full_again"]["max_c"] < 100
    # the cooling gets worse: coolant 40 -> 75 C, then 97 C, then no flow
    dut.cfg_cool_mc.value = 75000
    out["coolant_75"] = await s.run(1500)
    assert out["coolant_75"]["light"] and not out["coolant_75"]["severe"] and out["coolant_75"]["rate_tb_s"] < 0.4 * ceiling
    dut.cfg_cool_mc.value = 97000
    out["coolant_97"] = await s.run(1500)
    assert out["coolant_97"]["severe"] and out["coolant_97"]["cattrip"] and not out["coolant_97"]["shutdown"]
    dut.cfg_cool_mc.value = 60000
    out["coolant_60"] = await s.run(1500)
    assert not out["coolant_60"]["severe"] and out["coolant_60"]["ces"] and out["coolant_60"]["rate_tb_s"] > 0
    dut.cfg_cool_mc.value = 104000
    out["coolant_104"] = await s.run(1500)
    assert out["coolant_104"]["shutdown"]
    dut._log.info(json.dumps(out, indent=1))
    if not os.environ.get("NO_RESULTS"):
        save("closed loop, step 83, prop 173, period 100 us, LTT 85", {**out, "ceiling_tb_s": round(ceiling, 4)})


@cocotb.test()
async def sum_alone(dut):
    """The same without the proportional part: why it is there."""
    out = {}
    for step in (10, 83, 255):
        await start(dut, cfg_plant=1, cfg_prop=0, cfg_step=step)
        s = Loop(dut)
        while not int(dut.light.value) & 1:
            await s.run(1, clear=False)
        first, late = await s.run(500), await s.run(500)
        out[step] = dict(first_500_ms=first, next_500_ms=late)
    dut._log.info(json.dumps(out, indent=1))
    if not os.environ.get("NO_RESULTS"):
        save("closed loop without the proportional part, by step", out)


@cocotb.test()
async def fair(dut):
    """One channel has a reset during light throttling: all get the same share again."""
    await start(dut, cfg_plant=1)
    s = Loop(dut)
    await s.run(800)
    dut.ch_rst_n.value = (1 << NCH) - 2
    await s.run(50)
    dut.ch_rst_n.value = (1 << NCH) - 1
    dut.cold.value = 0
    now = await s.run(10)
    rows = [now]
    for _ in range(6):
        rows.append(await s.run(50))
    dut._log.info(" ".join(f"{r['share_min']}..{r['share_max']}" for r in rows))
    assert rows[-1]["share_max"] - rows[-1]["share_min"] < 0.02 and max(r["max_c"] for r in rows) < 100
    if not os.environ.get("NO_RESULTS"):
        save("shares after the reset of one channel, 10 ms and then every 50 ms", [[r["share_min"], r["share_max"]] for r in rows])
