"""Speed, latency and use of the wire of two die-to-die adapters over the behavioural PHY.

cfg_lat is the time from RDI to RDI in cycles. All flits are compared as in the function tests.
Results: ucie_adapter_rate[_PARAMETERS].json, every test adds its part.
"""
import json
import os
from pathlib import Path

import cocotb
from adapter_lib import FLIP, PARAMS, SLOTS, share, test, write_plan

OUT = Path(os.environ["RESULTS"]) / f"{os.environ['TAG']}.json"
RES = json.loads(OUT.read_text()) if OUT.exists() else {
    "places_in_retry_buffer": SLOTS, "parameters": PARAMS, "clock_GHz": 1.0, "bytes_per_flit": 256, "useful_bytes_per_flit": 250}
ACK_FLITS = PARAMS.get("ACK_FLITS", 8)


def save(name, value):
    RES[name] = value
    OUT.write_text(json.dumps(RES, indent=1) + "\n")
    cocotb.log.info(f"{name}: {value}")


async def steady(link, cycles, warm=None, rate=1000):
    """flits accepted per cycle in each direction over `cycles` cycles, after `warm` cycles"""
    link.push(1 << 24, cfg_rate=rate)
    await link.cycles(warm or 400 + 8 * int(link.dut.cfg_lat.value))
    a, t = link.get("n_sent"), int(link.dut.cycle.value)
    ca = link.counters()
    await link.cycles(cycles)
    b, u = link.get("n_sent"), int(link.dut.cycle.value)
    cb = link.counters()
    link.clean()
    return [(y - x) / (u - t) for x, y in zip(a, b)], [{k: y[k] - x[k] for k in x} for x, y in zip(ca, cb)]


@test
async def throughput(link):
    """At which wire latency does the retry buffer no longer cover the round trip?"""
    both, one, calc = {}, {}, {}
    trip = lambda lat: 2 * lat + 9                              # from the note: accepted until its place is free again
    for lat in (1, 2, 4, 6, 8, 10, 11, 12, 16, 20, 23, 24, 25, 26, 27, 28, 32, 40, 48, 55, 56, 58, 59, 64, 80):
        await link.reset(cfg_lat=lat)
        await link.up()
        r, _ = await steady(link, 3000)
        both[lat] = [round(x, 4) for x in r]
        await link.reset(cfg_lat=lat)
        await link.up()
        r, _ = await steady(link, 3000, rate=(1000, 0))
        one[lat] = round(r[0], 4)
        # alone, a flit may wait for 7 others until it is acknowledged; with traffic the other way for one
        need = trip(lat) + ACK_FLITS - 1, trip(lat) + 1
        calc[lat] = [round(min(1, SLOTS / n), 4) for n in need]
        assert (one[lat] == 1) == (need[0] <= SLOTS) and (both[lat] == [1, 1]) == (need[1] <= SLOTS), (lat, need, SLOTS, one[lat], both[lat])
    save("flits_per_cycle_one_direction_by_wire_latency", one)
    save("flits_per_cycle_both_directions_by_wire_latency", both)
    save("calculated_one_and_both_directions", calc)
    save("longest_wire_latency_without_gaps", dict(one_direction=max([k for k in one if one[k] == 1], default=0),
                                                   both_directions=max([k for k in both if both[k] == [1, 1]], default=0)))


@test
async def latency(link):
    """FDI to FDI, without errors"""
    res = {}
    for lat in (1, 8, 20):
        await link.reset(cfg_lat=lat)
        await link.up()
        link.push(2000, cfg_rate=300)
        await link.drain()
        res[lat] = dict(min=link.get("lat_min"), max=link.get("lat_max"))
        assert res[lat] == dict(min=[lat + 3] * 2, max=[lat + 3] * 2)
    save("fdi_to_fdi_cycles_by_wire_latency", res)


@test
async def overhead(link):
    """NOP flits: which share of the wire do acknowledgements take?"""
    res = {}
    for name, rate in {"both_full": (1000, 1000), "one_way_full": (1000, 0), "both_half": (500, 500), "one_way_tenth": (100, 0),
                       "one_full_other_tenth": (1000, 100)}.items():
        await link.reset(cfg_lat=8)
        await link.up()
        r, c = await steady(link, 20000, rate=rate)
        res[name] = dict(payload_flits_per_cycle=[round(x, 4) for x in r], nop_flits_per_cycle=[round(x["nops"] / 20000, 4) for x in c])
    save("nop_flits", res)


@test
async def broken_flits(link):
    """What a broken flit costs at full speed in both directions"""
    res = {}
    for one_in in (10000, 1000, 200, 100, 30):
        await link.reset(cfg_lat=8, cfg_err=share(1 / one_in))
        await link.up()
        n = 100000 if one_in >= 1000 else 30000
        r, c = await steady(link, n)
        k = sum(x["replays"] for x in c)
        lost = sum(1 - x for x in r) * n
        res[f"1/{one_in}"] = dict(flits_per_cycle=[round(x, 4) for x in r], repeats=k, cycles_lost_per_repeat=round(lost / max(k, 1), 1))
    save("broken_flits", res)
    cost = res["1/1000"]["cycles_lost_per_repeat"]
    flit = 2048e-15
    save("at_bit_error_rate_1e-15_calculated", dict(
        broken_flits=flit, seconds_between_repeats_per_direction=round(1 / (flit * 1e9)), share_of_bandwidth_lost=flit * cost,
        note="2048 bits per flit, 1e9 flits per second, cycles lost per repeat as measured at 1/1000"))


@test
async def one_error(link):
    """How long a single broken or lost flit holds up the traffic, by wire latency"""
    res = {}
    for lat in (1, 8, 20):
        for what, op in (("broken", FLIP), ("lost", 2)):
            write_plan(0, {1000: (op, 77)})
            write_plan(1, {})
            await link.reset(cfg_lat=lat, plan_on=1)
            await link.up()
            link.push(4000)
            await link.drain()
            c = await link.quiet()
            assert c[0]["replays"] == 1 and c[0]["seq"] + c[1]["seq"] == (op == 2)
            res[f"{what}, wire {lat}"] = dict(latency_worst=link.get("lat_max")[0], latency_else=link.get("lat_min")[0], flits_repeated=c[0]["repeated"])
        write_plan(0, {1999: (2, 0)})                           # the very last flit: no later one shows the gap
        await link.reset(cfg_lat=lat, plan_on=1)
        await link.up()
        link.push((2000, 0))
        await link.drain()
        c = await link.quiet()
        res[f"last one lost, wire {lat}"] = dict(latency_worst=link.get("lat_max")[0], latency_else=link.get("lat_min")[0], flits_repeated=c[0]["repeated"])
    save("one_error", res)


@test
async def management(link):
    """Times of the link management: from reset, over a Retrain, until a dead line is given up"""
    res = {}
    for sb in (120, 300):
        await link.reset(cfg_lat=8, cfg_sb_lat=sb)
        await link.until(lambda: int(link.dut.rst_n.value) == 1, 10, step=1)
        t = await link.until(lambda: link.get("state", 4) == [1, 1], 20000, step=1)
        link.push(1000)
        await link.drain()
        link.set(do_retrain=1)
        await link.until(lambda: link.get("state", 4) != [1, 1], 1000, step=1)
        link.set(do_retrain=0)
        u = await link.until(lambda: link.get("state", 4) == [1, 1], 20000, step=1)
        res[f"sideband latency {sb}"] = dict(reset_to_active=t, not_active_during_retrain=u)
    save("cycles_of_link_management", dict(res, note="the PHY model trains for 48 cycles; a sideband packet of n words takes 40 n + 40 cycles plus the latency"))
    await link.reset(cfg_lat=8)
    await link.up()
    link.push(1 << 20)
    await link.cycles(300)
    link.set(cfg_lose=(share(1), share(1)))
    t = await link.until(lambda: int(link.dut.n_trains.value) == 1, 20000, step=1)
    u = await link.until(lambda: link.get("state", 4) == [10, 10], 20000, step=1)
    save("cycles_until_a_dead_line_is", dict(trained_again=t, given_up=t + u))
