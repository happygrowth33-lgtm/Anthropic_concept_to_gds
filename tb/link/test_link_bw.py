"""Bandwidth, latency and use of the flits, measured at the AXI ports of the NPU end.

One flit of 256 bytes per direction and cycle, 1 GHz: bytes per cycle are GB/s. All
data are checked as in the functional tests. The base die is a memory that answers
at once, so what is measured is the link alone.
"""
import json
import os
from pathlib import Path

import cocotb
import numpy as np

from link_lib import *

OUT = Path(os.environ["RESULTS"]) / f"{os.environ['TAG']}.json"
RES = json.loads(OUT.read_text()) if OUT.exists() else {
    "parameters": DEPTH, "clock_GHz": 1.0, "fdi_bytes_per_cycle": 256, "cases": {}}        # every test runs on its own
HIGH = 1 << 35


def save(name, **kw):
    RES["cases"][name] = kw
    RES["summary"] = summary({k: v.get("read_GBps") for k, v in RES["cases"].items()})
    OUT.write_text(json.dumps(RES, indent=1) + "\n")
    cocotb.log.info(f"{name}: " + ", ".join(f"{k}={v}" for k, v in kw.items() if not isinstance(v, (dict, list))))


def summary(gb):
    """The figure of the specification next to the measured ones, bytes per ns of one channel."""
    raw = RES["fdi_bytes_per_cycle"] * RES["clock_GHz"]
    return dict(raw_per_direction=raw,
                specification=dict(table_2_efficiency=0.75, table_2=0.75 * raw, section_5_1_2_3=188.0),
                read_64_beat_bursts_4_ports=gb.get("read_bursts_4_ports"),
                read_64_beat_bursts_share_of_raw=round((gb.get("read_bursts_4_ports") or 0) / raw, 4),
                read_by_burst_length_4_ports={"1": gb.get("read_64B_4_ports")}
                | {k.split("_")[1]: v for k, v in gb.items() if "_beat_bursts_" in k} | {"64": gb.get("read_bursts_4_ports")},
                read_with_10_percent_writes=gb.get("read_bursts_10pct_writes"),
                read_by_wire_latency={k.split("_")[-1]: v for k, v in gb.items() if k.startswith("read_bursts_wire_")})


def measure(log):
    """Bytes per cycle in a steady stretch of the run, at the ports and in the flits."""
    lo, hi = window(np.sort(log.h_r["t"] if len(log.h_r["t"]) else log.d_w["t"]))
    r, w = gbps(log.h_r, lo, hi), gbps(log.d_w, lo, hi)
    return dict(read_GBps=round(r, 2), write_GBps=round(w, 2), read_of_raw=round(r / 256, 4), write_of_raw=round(w / 256, 4),
                writes_among_bytes=round(w / (r + w), 4), window=[lo, hi],
                read_GBps_per_port=[round(gbps(port(log.h_r, p), lo, hi), 2) for p in range(4)],
                die_to_npu=log.tx[1].share(lo, hi), npu_to_die=log.tx[0].share(lo, hi))


async def case(dut, name, ar=None, aw=None, note="", **kw):
    await reset(dut, **{"cfg_mlat": 10, **kw})
    log, ar, aw = await play(dut, ar, aw)
    check(log, ar, aw)
    left = check_credits(log)
    m = measure(log)
    save(name, **m, note=note, bytes_checked=int(64 * (len(log.h_r["t"]) + len(log.d_w["t"]))),
         least_credit_left={f"{'die' if k[0] else 'npu'} sends {k[2]}": v for k, v in left.items() if k[1] == 0})
    return m


@cocotb.test()
async def bursts(dut):
    """The number the specification puts at 75 %: 64-beat reads on four ports."""
    await case(dut, "read_bursts_4_ports", [pages(250, p) for p in range(4)])


@cocotb.test()
async def bursts_mixed(dut):
    """The same when the base die mixes the beats of several pages."""
    await case(dut, "read_bursts_4_ports_interleaved", [pages(160, p) for p in range(4)], cfg_ilv=8, cfg_mjit=100)


@cocotb.test()
async def fewer_ports(dut):
    await case(dut, "read_bursts_1_port", [pages(100 * (p == 0), p) for p in range(4)])
    await case(dut, "read_bursts_2_ports", [pages(100 * (p < 2), p) for p in range(4)])
    await case(dut, "read_bursts_3_ports", [pages(120 * (p < 3), p) for p in range(4)])


@cocotb.test()
async def single_reads(dut):
    """One request per 64 bytes, as many outstanding as the lane may have."""
    await case(dut, "read_64B_4_ports", [singles(4000, p) for p in range(4)], cfg_max_rd=4096,
               note=f"{DEPTH['RD_MO']} requests in service per port at the base die")
    await case(dut, "read_64B_1_port", [singles(4000 * (p == 0), p) for p in range(4)], cfg_max_rd=4096)


@cocotb.test()
async def burst_lengths(dut):
    """Between single reads and pages: from which length on do the requests stop being the limit?"""
    for beats in (2, 4, 8, 16, 32):
        await case(dut, f"read_{beats}_beat_bursts_4_ports", [runs(5000 // beats, p, beats) for p in range(4)], cfg_max_rd=4096)


@cocotb.test()
async def with_writes(dut):
    """Reads as fast as they go, writes paced to a share of all bytes moved."""
    for pct in (2, 5, 10):
        n = 130
        gap = int(4096 * 4 / 215 * (100 - pct) / pct)       # one 4 KiB write per port in so many cycles
        k = max(2, int(n * pct / (100 - pct)))
        await case(dut, f"read_bursts_{pct}pct_writes", [pages(n, p) for p in range(4)],
                   [pages(k, p, first=HIGH >> 14, gap=gap) for p in range(4)], note=f"one 4 KiB write per port every {gap} cycles")


@cocotb.test()
async def writes_only(dut):
    await case(dut, "write_bursts_1_port", None, [pages(60 * (p == 0), p, first=HIGH >> 14) for p in range(4)])
    await case(dut, "write_bursts_4_ports", None, [pages(120, p, first=HIGH >> 14) for p in range(4)])


@cocotb.test()
async def latency(dut):
    """What the link adds: NPU request to first data, less what the memory took."""
    for lat in (11, 1):
        await reset(dut, cfg_lat=lat)
        log, ar, aw = await play(dut, [cmds(20, gap=400, id=np.arange(20), addr=(np.arange(20).astype(np.uint64) * 4 + p) * 4096) for p in range(4)])
        check(log, ar, aw)
        h = port(log.h_r, 0)["t"] - port(log.h_ar, 0)["t"]
        d = port(log.d_r, 0)["t"] - port(log.d_ar, 0)["t"]
        there = port(log.d_ar, 0)["t"] - port(log.h_ar, 0)["t"]
        back = port(log.h_r, 0)["t"] - port(log.d_r, 0)["t"]
        save(f"latency_idle_wire_{lat}", link_adds_cycles=[int((h - d).min()), int((h - d).max())], request_cycles=[int(there.min()), int(there.max())],
             data_cycles=[int(back.min()), int(back.max())], of_which_wire=2 * lat, note="one 64-byte read at a time")
    await reset(dut, cfg_mlat=10)
    log, ar, aw = await play(dut, [pages(160, p) for p in range(4)])
    check(log, ar, aw)
    lo, hi = window(np.sort(log.h_r["t"]))
    x = np.concatenate([port(log.h_r, p)["t"] - port(log.d_r, p)["t"] for p in range(4)])
    y = np.concatenate([port(log.d_ar, p)["t"] - port(log.h_ar, p)["t"] for p in range(4)])
    save("latency_full_load", data_cycles={k: float(np.percentile(x, q)) for k, q in (("p50", 50), ("p99", 99), ("max", 100))},
         request_cycles={k: float(np.percentile(y, q)) for k, q in (("p50", 50), ("p99", 99), ("max", 100))},
         note="64-beat reads on four ports; request cycles include waiting for one of the places in service")


async def wires(dut, lats):
    for lat in lats:
        await case(dut, f"read_bursts_wire_{lat}", [pages(90, p) for p in range(4)], cfg_lat=lat)


@cocotb.test()
async def wire_latency(dut):
    """The credit loop: at which wire latency do the read buffers stop covering it?"""
    await wires(dut, (5, 11, 20, 30))


@cocotb.test()
async def wire_latency_long(dut):
    await wires(dut, (40, 50, 60, 83))


@cocotb.test()
async def lossy(dut):
    """Repeated flits. A bit error rate of 1e-15 breaks one flit in 5e11; only a far worse line can be simulated."""
    for one_in in (1000, 200):
        name = f"read_bursts_one_flit_in_{one_in}_lost"
        await reset(dut, cfg_mlat=10, cfg_err=(1 << 32) // one_in)
        log, ar, aw = await play(dut, [pages(150, p) for p in range(4)])
        check(log, ar, aw)
        check_credits(log)
        m = measure(log)
        lo, hi = m["window"]
        t = log.cancels(0)
        k = int(((t >= lo) & (t < hi)).sum())
        idle = m["die_to_npu"]["slots"] - m["die_to_npu"]["flits"]
        cost = idle / max(k, 1)
        save(name, **m, replays_in_window=k, flit_slots_lost_per_replay=round(cost, 1),
             note="at a bit error rate of 1e-15 (2048 bits per flit) the loss is this many slots in 4.9e11 flits: "
                  f"{2048e-15 * cost:.1e} of the bandwidth")


@cocotb.test()
async def isolation(dut):
    """One port does not take its data: what do the other three get?"""
    await reset(dut, cfg_mlat=10, hr_pm=[1000, 0, 0, 0])
    ar, none = [pages(150, p) for p in range(4)], [cmds(0)] * 4
    since = await start(dut, ar, none)
    await finish(dut, ar, none, ports=(1, 2, 3))
    stuck = int(dut.n_r[0].value)
    await configure(dut, hr_pm=0)
    await finish(dut, ar, none)
    log = await logs(dut, since)
    check(log, ar, none)
    check_credits(log)
    t = np.sort(np.concatenate([port(log.h_r, p)["t"] for p in (1, 2, 3)]))
    lo, hi = window(t)
    save("one_port_blocked", blocked_port_beats=stuck, other_three_GBps=round(sum(gbps(port(log.h_r, p), lo, hi) for p in (1, 2, 3)), 2),
         per_port=[round(gbps(port(log.h_r, p), lo, hi), 2) for p in range(4)])
