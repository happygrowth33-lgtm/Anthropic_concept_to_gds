"""hbf_therm: states and arithmetic against a reference written from 9.2 and the formulas in the header; closed loop
with a thermal model of the stack. All values of the stack and of the registers stand in heat_loop.py."""
import json
import os
import random
import re
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer

from heat_loop import CASES, HOT, REGS, STACK, allowed, case, store

NORMAL, LIGHT, SEVERE, SHUT = range(4)
FULL = 65535
NCH = int(dict(p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p).get("NCH", 16))


def tttemp(rtt, ltt, stt, light=1, severe=1):
    """Thresholds in C."""
    v = [round((x - 60) * 2) for x in (rtt, ltt, stt)]
    return severe << 23 | v[2] << 16 | light << 15 | v[1] << 8 | v[0]


def pins(c):
    """The stack and the registers of a case, as the bench wants them."""
    return dict(cfg_cool_mc=round(1000 * c["cool_c"]), cfg_start_mc=round(1000 * c["cool_c"]), cfg_res_uk=round(1e6 * c["res_k_w"]), cfg_cap_uj=round(1e6 * c["cap_j_k"]),
                cfg_static_mw=round(1000 * c["static_w"]), cfg_page_pj=round(4096 * 8 * c["read_pj_bit"]), cfg_want_ps=WANT_PS,
                cfg_tttemp=tttemp(c["rtt"], c["ltt"], c["stt"]), cfg_period=c["period"], cfg_shut=2 * c["shut"], cfg_step=c["step"], cfg_prop=c["prop"],
                cfg_max_prog=c["max_prog"], cfg_gap_min=c["gap_min"], cfg_gap_max=c["gap_max"])


BASE = next(c for c in map(case, CASES) if c["dies"] == NCH)
RTT, LTT, STT, SHUTDOWN = (BASE[k] for k in ("rtt", "ltt", "stt", "shut"))
WANT_PS = int(4096 / 0.192)                             # 192 GB/s that the host asks of each channel
CEILING = allowed(BASE)                                 # TB/s that keep the stack at 85 C


def liquid(rest_c):
    """The liquid with which the stack without traffic gets that warm, 0.001 C."""
    return round((rest_c - BASE["static_w"] * BASE["res_k_w"]) * 1000)


DEF = dict(ch_rst_n=(1 << NCH) - 1, cold=1, armed=1, cfg_plant=0, tj_in=0, cfg_dt_ns=1000, cfg_sensor=100, ces_clr=0, he_ready=1, clear=0, **pins(BASE))


CLOCK = [None]


async def start(dut, **cfg):
    for k, v in {**DEF, **cfg}.items():
        getattr(dut, k).value = v
    dut.rst_n.value = 1
    if CLOCK[0] is None or CLOCK[0].done():     # one clock for each test, also when it starts the bench several times
        CLOCK[0] = Clock(dut.clk, 1, "ns").start()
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
async def reset_values(dut):
    """The registers that heat_loop.py works with are those of hbf_csr after a reset."""
    text = (Path(__file__).resolve().parents[2] / "rtl/hbf/hbf_csr_pkg.sv").read_text()
    circuit = {k: int(v, 16) for k, v in re.findall(r"\bI_(\w+)\s*= 32'h([0-9A-F]{8})\b", text)}
    c = {k: v[0] for k, v in REGS.items()}
    here = dict(TTTEMP=tttemp(c["rtt"], c["ltt"], c["stt"]), THCFG=c["prop"] << 16 | c["step"] << 8 | 2 * c["shut"],
                THPER=1000 * c["period"], THGAP=c["gap_max"] << 16 | c["gap_min"])     # THPER counts cycles of 1 ns, the bench has one for 1 us
    assert {k: hex(circuit[k]) for k in here} == {k: hex(v) for k, v in here.items()}
    assert circuit["WRCFG"] >> 8 & 0xFF == c["max_prog"]


@cocotb.test()
async def states(dut):
    """Random thresholds, temperatures at random and right at the thresholds, slow log, resets with and without loss of power.
    Each new temperature comes after one cycle with a wrong one, which must never show."""
    rng = random.Random(cocotb.RANDOM_SEED)     # SEED of run.py
    seen = set()
    await start(dut)
    for _ in range(240):
        cfg = {"cfg_tttemp": rng.randrange(128) << 16 | rng.randrange(128) << 8 | rng.randrange(128) | rng.choice((0x808000, 0x808000, 0x8000, 0x800000, 0)),
               "cfg_shut": rng.choice((0, 210, 231, 250))}
        if rng.random() < 0.7:                  # thresholds in the right order
            r, l, s = sorted(rng.sample(range(128), 3))
            cfg["cfg_tttemp"] = cfg["cfg_tttemp"] & 0x808000 | s << 16 | l << 8 | r
        for k, v in cfg.items():
            getattr(dut, k).value = v
        dut.armed.value = armed = int(rng.random() < 0.6)   # it counts from its first 1 on, whatever it does later
        dut.cold.value = cold = rng.randrange(2)
        was = int(dut.ces.value) & 1
        dut.tj_in.value = 100
        dut.he_ready.value = 0                  # a wrong event right after the reset has to wait
        dut.rst_n.value = 0
        await tick(dut, 3)
        assert not int(dut.cattrip.value), "CATTRIP in a reset"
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
        assert not int(dut.he_valid.value), "an event right after a reset"
        near = [120 + (cfg["cfg_tttemp"] >> k & 127) for k in (0, 8, 16)] + [cfg["cfg_shut"]] * (cfg["cfg_shut"] > 0)     # RTT, LTT, STT, shutdown
        for _ in range(40):
            tj = rng.choice(near) + rng.randrange(-1, 2) if rng.random() < 0.3 else min(255, max(100, tj + rng.randrange(-30, 34)))
            temps.append(tj)
            # the bits of a new value can arrive one after the other: this one must not count
            dut.tj_in.value = tj ^ 1 << rng.randrange(8) if rng.random() < 0.5 else rng.randrange(256)
            await tick(dut)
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
            elif clr:
                assert int(dut.ces.value) & 1, "the host has cleared CES while CATTRIP is still high"
            armed |= now
            ces |= int(armed and s in (SEVERE, SHUT))   # armed counts at once, the new temperature some cycles later
            old, end = s, None
            for _ in range(4):                  # it settles within a few steps
                s, end = next_state(s, tj, cfg), s
            assert s == end
            seen.add((old, s))
            for _ in range(14):
                assert int(dut.st_tj.value) in temps[-2:], (int(dut.st_tj.value), temps[-2:])
                assert not (old == NORMAL and s >= SEVERE and int(dut.light.value) & 1), "light throttling on the way from normal to severe"
                await tick(dut)
            if ready:
                assert told[-1][0] == s and told[-1][1] in (temps if s == old else [tj]), (told[-3:], temps[-3:], s)
            ces |= int(armed and s in (SEVERE, SHUT))
            got = tuple(int(getattr(dut, k).value) & 1 for k in ("light", "severe", "cattrip", "shutdown", "ces"))
            assert got == (s == LIGHT, s >= SEVERE, armed and s >= SEVERE, s == SHUT, ces), (got, s, tj, hex(cfg["cfg_tttemp"]))
            assert int(dut.st_tj.value) == tj
            assert (int(dut.thr_gap.value) == 0 and int(dut.thr_max_prog.value) == BASE["max_prog"]) or s != NORMAL
        assert all(a[0] != b[0] for a, b in zip(told, told[1:])) and (cfg["cfg_tttemp"] >> 15 & 1 or all(k != LIGHT for k, _ in told)), told
        logger.cancel()
    dut._log.info(f"state changes seen: {sorted(seen)}")
    assert {(0, 1), (1, 0), (1, 2), (2, 1), (2, 3), (0, 2), (1, 3), (2, 0)} <= seen


@cocotb.test()
async def by_hand(dut):
    """What the random temperatures do not bring. The host clears an enable bit of TTTEMP while its stage is on. The state follows the
    temperature two cycles later, and CATTRIP follows the state one cycle later. And armed comes just before severe throttling ends, so
    CATTRIP is high for 6 to 1 cycles only: CES has to keep it."""
    c = {k: v[0] for k, v in REGS.items()}
    await start(dut, tj_in=100)
    for tj, bits, want in ((170, {}, LIGHT), (170, dict(light=0), NORMAL), (170, {}, LIGHT), (201, {}, SEVERE), (201, dict(severe=0), LIGHT), (201, {}, SEVERE),
                           (201, dict(severe=0, light=0), NORMAL), (201, dict(light=0), SEVERE), (161, dict(light=0), SEVERE), (160, dict(light=0), NORMAL)):
        dut.cfg_tttemp.value = tttemp(c["rtt"], c["ltt"], c["stt"], **bits)
        dut.tj_in.value = tj
        await tick(dut, 14)
        got = tuple(int(getattr(dut, k).value) & 1 for k in ("light", "severe", "cattrip"))
        assert got == (want == LIGHT, want == SEVERE, want == SEVERE), (tj, bits, got, want)
    await start(dut, tj_in=100)
    old = (0, 0, 0)                             # light, severe, shutdown
    for temp, new in ((LTT, (1, 0, 0)), (RTT, (0, 0, 0)), (STT, (0, 1, 0)), (LTT - 0.5, (1, 0, 0)), (STT, (0, 1, 0)), (SHUTDOWN, (0, 1, 1))):
        dut.tj_in.value = tj = int(2 * temp)
        for _ in range(9):
            if int(dut.st_tj.value) == tj:
                break
            await tick(dut)
        got = []
        for _ in range(4):
            got.append(tuple(int(getattr(dut, k).value) & 1 for k in ("light", "severe", "shutdown", "cattrip")))
            await tick(dut)
        assert got == [(*old, old[1])] * 2 + [(*new, old[1]), (*new, new[1])], (temp, got)
        old = new
    cycles = []
    for late in range(8):                       # cycles from the new temperature to armed
        await start(dut, tj_in=2 * STT, armed=0)
        await tick(dut, 14)
        assert int(dut.severe.value) & 1 and int(dut.cattrip.value) == int(dut.ces.value) == 0
        dut.tj_in.value = 2 * LTT - 1
        high = 0
        for t in range(20):
            dut.armed.value = int(t >= late)
            await tick(dut)
            high += int(dut.cattrip.value) & 1
        assert int(dut.ces.value) & 1 == (high > 0), (late, high)
        cycles.append(high)
    assert {0, 1, 2, 3} <= set(cycles), cycles


@cocotb.test()
async def arithmetic(dut):
    """Sum, share, gap and number of programs after every period, for random registers and temperatures; the host moves LTT while it is on.
    Without severe throttling, the sensor may show anything above RTT. Then severe throttling at any moment of a period: a step that is
    under way ends, after it nothing moves, and light throttling goes on from there."""
    rng = random.Random(cocotb.RANDOM_SEED)
    steps = 0
    await start(dut)
    for _ in range(25):
        rtt, ltt, stt = sorted(rng.sample(range(120, 248), 3))
        severe = int(rng.random() < 0.7)
        if not severe:                          # more than 64 C above LTT
            rtt, ltt, stt = *sorted(rng.sample(range(120, 130), 2)), 130
        cfg = dict(cfg_step=rng.choice((0, 1, 83, rng.randrange(256))), cfg_prop=rng.choice((0, 173, rng.randrange(256))), cfg_max_prog=rng.choice((0, 1, 128, 255)),
                   cfg_gap_min=rng.choice((21, 1, 100, 65535)), cfg_gap_max=rng.choice((1024, 65535, 200)), cfg_period=rng.randrange(64, 90),
                   cfg_tttemp=tttemp(rtt / 2, ltt / 2, stt / 2, severe=severe), cfg_shut=0)
        for k, v in cfg.items():
            getattr(dut, k).value = v
        now = lambda: tuple(int(getattr(dut, s).value) for s in ("st_share", "thr_gap", "thr_max_prog"))
        dut.tj_in.value = 100
        dut.rst_n.value = 0
        await tick(dut, 3)
        assert now() == (FULL, 0, 0), ("in the reset", now())
        dut.rst_n.value = 1
        await tick(dut, 10)
        assert now() == (FULL, 0, cfg["cfg_max_prog"]), ("before light throttling", now())
        total, tj = FULL, ltt
        dut.tj_in.value = tj
        for t in range(20):
            if int(dut.light.value) & 1:
                break
            await tick(dut)
        assert int(dut.light.value) & 1, "no light throttling at LTT"
        for k in range(60):
            e = tj - ltt
            total = min(FULL, max(0, total + (FULL - total >> 9) - cfg["cfg_step"] * e))
            share = min(FULL, max(0, total - 64 * cfg["cfg_prop"] * e))
            if share > 1 and k % 4 == 3:        # a division with the largest rest, or without one
                dut.cfg_gap_min.value = cfg["cfg_gap_min"] = -pow(1 << 16, -1, share) % share if share % 2 else share // (share & -share)
            gap = min(cfg["cfg_gap_max"], (cfg["cfg_gap_min"] << 16) // share if share else 1 << 32)
            prog = min(cfg["cfg_max_prog"], max(1, cfg["cfg_max_prog"] * (share + 1) >> 16))
            await tick(dut, cfg["cfg_period"] - 10)
            assert now() == (share, gap, prog), (k, e, now(), (share, gap, prog), cfg)
            tj = min(stt - 1, max(rtt + 1, tj + rng.randrange(-20, 24))) if severe else rng.randrange(rtt + 1, 256)     # above RTT, below STT
            dut.tj_in.value = tj
            if k % 15 == 14:
                ltt = rng.randrange(rtt + 1, stt)
                dut.cfg_tttemp.value = tttemp(rtt / 2, ltt / 2, stt / 2, severe=severe)
            await tick(dut, 10)
            steps += 1
        for _ in range(3 if severe and rtt + 1 < ltt else 0):
            dut.tj_in.value = ltt               # here the sum only leaks
            await tick(dut, 200 + rng.randrange(100))
            before = now()[0]
            dut.tj_in.value = stt
            await tick(dut, 50)
            still, most = now(), (cfg["cfg_step"] + 64 * cfg["cfg_prop"]) * (stt - ltt)     # one more step at most, with the new temperature or the old one
            assert int(dut.severe.value) & 1 and max(0, before - most) <= still[0] <= before + (FULL - before >> 9), (before, still, cfg)
            await tick(dut, rng.randrange(100, 300))
            assert now() == still, (still, now())
            dut.tj_in.value = ltt - 1
            for _ in range(57):
                await tick(dut)
                share, gap, _ = now()
                assert gap == min(cfg["cfg_gap_max"], (cfg["cfg_gap_min"] << 16) // share if share else 1 << 32), (still, now())
            assert int(dut.light.value) & 1
    dut._log.info(f"{steps} steps of the controller compared")


@cocotb.test()
async def periods(dut):
    """THPER from 0 to 1,000 and its value after a reset: the first step comes at once, then one every so many cycles, but none begins while
    one is under way. If the host shortens the period after the new one has already passed, the next step comes at once, too."""
    await start(dut, cfg_step=1, cfg_prop=0)
    for period in (0, 1, 2, 7, 39, 40, 41, 64, 100, 1000, 1000 * REGS["period"][0]):
        dut.cfg_period.value = period
        dut.tj_in.value = 100
        await tick(dut, 60)
        assert int(dut.st_share.value) == FULL
        dut.tj_in.value = 2 * LTT + 1           # one step of temperature above LTT: the share falls by one every time
        for t in range(60):
            await tick(dut)
            if int(dut.st_share.value) != FULL:
                break
        assert t < 55, ("the first step comes late", period)
        look = 50 if period > 10_000 else 1     # cycles between two looks
        last, times = FULL - 1, [0]
        for t in range(look, 12 * max(period, 80), look):
            await tick(dut, look)
            now = int(dut.st_share.value)
            if now != last:
                assert now == last - 1
                last = now
                times.append(t)
        want = 40 if period == 0 else period * -(-40 // period)
        gaps = {b - a for a, b in zip(times, times[1:])}
        assert len(times) >= 10 and gaps == {want}, (period, len(times), gaps, want)
    for period, short in ((1000, 100), (1000, 0), (100_000, 300)):
        dut.cfg_period.value = period
        dut.tj_in.value = 100
        await tick(dut, 60)
        dut.tj_in.value = 2 * LTT + 1
        await tick(dut, period // 2)
        assert int(dut.st_share.value) == FULL - 1
        dut.cfg_period.value = short
        await tick(dut, 60)
        assert int(dut.st_share.value) == FULL - 2, ("no step after the period got shorter", period, short)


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
        f = {k: int(getattr(d, k).value) for k in ("temp_mc", "temp_min", "temp_max", "hot_n", "share_min", "share_max", "light", "severe", "cattrip", "shutdown", "ces")}
        return dict(rate_tb_s=round((int(d.pages_m.value) - p0) / 1000 * 4096 / (ms * 1e-3) / 1e12, 4), end_c=f["temp_mc"] / 1000,
                    min_c=f["temp_min"] / 1000, max_c=f["temp_max"] / 1000, above_85_ms=round(f["hot_n"] * dt / 1e6, 1), share_min=round(f["share_min"] / FULL, 3),
                    share_max=round(f["share_max"] / FULL, 3), light=f["light"] & 1, severe=f["severe"] & 1, cattrip=f["cattrip"] & 1,
                    shutdown=f["shutdown"] & 1, ces=f["ces"] & 1)


    async def begin(self, ms=100):
        """Up to LTT with all the traffic, then the first `ms` of light throttling."""
        up = 0
        while not int(self.d.light.value) & 1:
            await self.run(1, clear=False)
            up += 1
            assert up < 2000
        return up, await self.run(ms)


def save(name, row):
    if NCH != 16:
        return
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
    """Heat-up from the temperature of the liquid with all the traffic, steady state, cool-down, again, then cooling that fails up to
    the shutdown: liquid with which the stack without traffic is 6 K below LTT, just above STT, cool again, above the shutdown."""
    await start(dut, cfg_plant=1)
    s, out = Loop(dut), {}
    up, first = await s.begin()
    out["heat_up"] = dict(ms_from_the_liquid_to_ltt=up)
    out["first_100_ms_of_light"] = first
    out["settling"] = await s.run(400)
    out["steady"] = st = await s.run(500)
    dut._log.info(json.dumps(out))
    assert st["light"] and not st["severe"] and not st["ces"]
    assert st["max_c"] <= HOT and 0.95 * CEILING < st["rate_tb_s"] < CEILING, (st, CEILING)
    assert first["max_c"] < HOT + 1.5 and first["above_85_ms"] < 20, first
    dut.cfg_want_ps.value = WANT_PS * 8                             # an eighth of the traffic: back to normal
    out["little_traffic"] = await s.run(600)
    assert not out["little_traffic"]["light"] and int(dut.thr_gap.value) == 0
    dut.cfg_want_ps.value = WANT_PS
    out["full_again"] = await s.run(400)
    out["full_again_steady"] = await s.run(300)
    assert out["full_again"]["light"] and out["full_again"]["max_c"] < HOT + 1.5 and out["full_again_steady"]["max_c"] <= HOT
    for name, rest in (("little_cooling", LTT - 6), ("too_hot", STT + 1), ("cooler_again", LTT - 21), ("no_cooling", SHUTDOWN + 3)):
        dut.cfg_cool_mc.value = liquid(rest)
        out[name] = {"liquid_c": liquid(rest) / 1000, "at_rest_c": rest, **await s.run(1500)}
    assert out["little_cooling"]["light"] and not out["little_cooling"]["severe"] and out["little_cooling"]["rate_tb_s"] < 0.4 * CEILING
    assert out["too_hot"]["severe"] and out["too_hot"]["cattrip"] and not out["too_hot"]["shutdown"]
    assert not out["cooler_again"]["severe"] and out["cooler_again"]["ces"] and out["cooler_again"]["rate_tb_s"] > 0
    assert out["no_cooling"]["shutdown"]
    dut._log.info(json.dumps(out, indent=1))
    save("the stack", STACK)
    save("the registers", REGS)
    save("closed loop", {**out, "tb_s_that_keep_85_c": round(CEILING, 4)})


@cocotb.test()
async def stacks(dut):
    """First peak and steady state for every case of heat_loop.py with so many dies, one row for each in hbf_boot_heat_loop.json."""
    for name in CASES:
        c = case(name)
        if c["dies"] != NCH:
            continue
        await start(dut, cfg_plant=1, **pins(c))
        s = Loop(dut)
        up, first = await s.begin()
        await s.run(300)
        st = await s.run(300)
        r = store(name, "RTL", c, os.environ["SOURCES"], os.environ["COMMAND"], first_max_c=first["max_c"], above_85_ms=first["above_85_ms"],
                  settled_min_c=st["min_c"], settled_max_c=st["max_c"], tbs=st["rate_tb_s"], ms_to_ltt=up)
        dut._log.info(json.dumps(r))
        if "old reset values" in name:                  # why they had to change
            assert r["first_peak_k"] > 9 and r["settled_c"] > HOT + 2, r
        elif "step 83" in name:                         # why 128
            assert r["settled_c"] > c["ltt"] + 0.9, r
        else:
            assert r["first_peak_k"] < 2.5 and r["above_85_ms"] < 20 and r["settled_max_c"] <= HOT and 0.95 * r["tbs_allowed"] < r["tbs"] < r["tbs_allowed"], r


@cocotb.test()
async def sum_alone(dut):
    """The same without the proportional part: why it is there."""
    out = {}
    for step in (16, 128, 255):
        await start(dut, cfg_plant=1, cfg_prop=0, cfg_step=step)
        s = Loop(dut)
        await s.begin(1)
        first, late = await s.run(500), await s.run(500)
        assert NCH != 16 or first["max_c"] > HOT + 2, first
        out[step] = dict(first_500_ms=first, next_500_ms=late)
    dut._log.info(json.dumps(out, indent=1))
    save("closed loop without the proportional part, by step", out)


@cocotb.test()
async def slow_sensor(dut):
    """How often the temperature has to be new: 1 ms is enough, 10 ms are too long."""
    out = {}
    for ms in (1, 3, 10):
        await start(dut, cfg_plant=1, cfg_sensor=1000 * ms)
        s = Loop(dut)
        _, first = await s.begin()
        await s.run(200)
        out[ms] = dict(first_100_ms=first, late=await s.run(300))
    dut._log.info(json.dumps(out, indent=1))
    save("closed loop, ms between two values of the sensor", out)
    assert out[1]["first_100_ms"]["max_c"] < HOT + 1.5 and out[1]["late"]["max_c"] <= HOT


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
    save("shares after the reset of one channel, 10 ms and then every 50 ms", [[r["share_min"], r["share_max"]] for r in rows])
