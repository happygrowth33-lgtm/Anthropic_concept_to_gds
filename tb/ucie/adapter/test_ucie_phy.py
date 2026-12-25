"""Adapter and logical PHY together, down to the lanes: tb/ucie/phy/rdi_phy.sv stands in the place of rdi_model.sv.

The lanes (tb/ucie/lane_model.sv, a model) have random bit offsets and skews and one broken data lane per direction,
which the PHY replaces by a spare lane. Every flit is compared at the FDIs; the first test also has the reference
check every flit at the RDI. Results: ucie_adapter_phy.json, every test adds its part.
"""
import json
import os
from pathlib import Path

import cocotb
from adapter_lib import ACTIVE, LINKERROR, SLOTS, WORK, share, test
import adapter_ref as ref

OUT = Path(os.environ["RESULTS"]) / f"{os.environ['TAG']}.json"
RES = json.loads(OUT.read_text()) if OUT.exists() else {"note": "drivers, samplers, clocks and wires are a model"}


def save(name, value):
    RES[name] = value
    OUT.write_text(json.dumps(RES, indent=1) + "\n")
    cocotb.log.info(f"{name}: {value}")


async def begin(link, **cfg):
    await link.reset(**cfg)
    return await link.until(lambda: link.get("state", 4) == [ACTIVE, ACTIVE], 100_000)


def trains(link):
    return int(link.dut.n_trains.value)


@test
async def clean_lanes(link):
    """from reset to Active, one flit per cycle both ways, latency from FDI to FDI, the reference on a logged run"""
    up = []
    for k in range(3):
        link.set(log=0)
        await link.cycles(3) if k else None
        up.append(await begin(link, log=1))
        link.push(300)
        await link.drain()
        c = await link.quiet()
        await link.stop_log()
        res = ref.check_run(WORK, SLOTS)
        assert [x["tx"] for x in res] == [300, 300] == [x["rx"] for x in res] and [x["crc"] for x in res] == [0, 0]
        assert [x["replays"] for x in c] == [0, 0], c
    link.set(lat_clr=1)
    await link.cycles(2)
    link.set(lat_clr=0)
    link.push(10000)
    t = await link.drain(step=1)
    worst, n = max(link.get("lat_max")), await link.quiet()
    assert t <= 10000 + worst + 12 and [x["replays"] for x in n] == [0, 0], (t, n)
    save("clean_lanes", dict(cycles_from_reset_to_active=up, flits_each_way=10000, cycles=t, fdi_to_fdi_min=link.get("lat_min"),
                             fdi_to_fdi_max=link.get("lat_max")))


@test
async def wrong_bits(link):
    """single wrong bits on the lanes, one flit in 1000 and one in 100"""
    res = {}
    for one_in, n in ((1000, 40000), (100, 15000)):
        await begin(link, cfg_err=share(1 / one_in))
        link.push(n)
        t = await link.drain()
        c = await link.quiet()
        k = sum(x["replays"] for x in c)
        assert k > n / one_in and trains(link) == 0, c
        res[f"1/{one_in}"] = dict(flits_each_way=n, cycles=t, broken_flits=link.get("phy_hurt"), repeats=[x["replays"] for x in c],
                                  crc_errors=[x["crc"] for x in c])
    save("wrong_bits", res)


@test
async def lane_breaks(link):
    """a data lane stops in the middle of the traffic: every flit is broken, the adapter asks for a Retrain, the PHY takes a
    spare lane, the traffic goes on without a loss"""
    res = []
    for lane in (0, 33, 63):
        await begin(link, cfg_stuck_lane=lane)
        link.push(6000)
        await link.cycles(2000)
        link.set(cfg_stuck=1)
        t = await link.until(lambda: link.get("state", 4) != [ACTIVE, ACTIVE], 20_000, step=1)
        u = await link.until(lambda: link.get("state", 4) == [ACTIVE, ACTIVE], 60_000, step=1)
        await link.drain()
        c = await link.quiet()
        assert trains(link) == 1 and sum(x["retrains"] for x in c) >= 1, (trains(link), c)
        res.append(dict(lane=lane, cycles_until_the_retrain=t, cycles_of_the_retrain=u))
    save("lane_breaks", res)


@test
async def valid_lane_disturbed(link):
    """the PHY itself asks for the Retrain; what is on the way then is repeated"""
    await begin(link)
    link.push(8000)
    for k in range(3):
        await link.cycles(1000 + 77 * k)
        link.set(do_retrain=1)
        await link.cycles(1)
        link.set(do_retrain=0)
        await link.until(lambda: trains(link) == k + 1, 5000)
        await link.up(60_000)
    await link.drain()
    await link.quiet()


@test
async def protocol_layer_wants_a_retrain(link):
    await begin(link)
    link.push(3000)
    await link.cycles(500)
    link.set(p_retrain=1)
    await link.until(lambda: trains(link) == 1, 5000)
    link.set(p_retrain=0)
    await link.drain()
    await link.quiet()


@test
async def sideband_errors(link):
    """one sideband packet in ten broken: bring-up takes longer, nothing else"""
    up = []
    for _ in range(4):
        up.append(await begin(link, cfg_sb_err=share(0.1)))
        link.push(300)
        await link.drain()
    save("cycles_from_reset_to_active_with_broken_sideband_packets", up)


@test
async def link_error(link):
    """one protocol layer gives up during traffic: both sides end in LinkError and nothing wrong came out before"""
    await begin(link)
    link.push(3000)
    await link.cycles(400)
    link.set(p_linkerror=1)
    await link.until(lambda: link.get("state", 4) == [LINKERROR, LINKERROR], 20_000)
    link.clean()
