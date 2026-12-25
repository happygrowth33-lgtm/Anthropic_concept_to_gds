#!/usr/bin/env python3
"""What refreshes and cache writes cost the experts per day: measured cost of one piece of work x pieces per second.

  python tb/hbf_client/cost.py        reads results/hbf_client_day.json, writes results/hbf_client_cost.json

Measured (rows of run.py day, 128 planes, no HBM in between): how much longer a stream of experts takes because of
  one row of pages read and written again (128 pages, in groups of 64), one single new page, 64 new pages at a time,
  the first pages of 64 new blocks with an erase before them.
Calculated here: how often each of them is needed, and the share of the time that is lost. Besides it the simple
calculation: a stream that reads all planes in turn stands still as long as one plane is busy, except for what the reader
has in its buffers (256 pages, 5.5 us at full rate).
A layer ends when all 16 channels have read their part. Channels that do this work at the same moment lose the share given
here together; if each does it in another layer, the stack loses up to 16 times as much (share_lost_apart).
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STACK, CHANNELS, PAGE, PLANES, ROWS, GROUP = 512 * 2**30, 16, 4096, 128, 1024, 64
RATE = 192.0                                            # GB/s of a channel
BUFFER_US = 2 * PLANES * PAGE / RATE / 1000
LOADS = {  # bytes per second and stack, and how the pages come
    "refresh of 512 GiB in 24 h": (STACK / 86400, "rows"),
    "refresh after read disturb, 0.79 GB/s": (0.79e9, "rows"),
    "refresh after read disturb, 3.4 GB/s": (3.4e9, "rows"),
    "cache writes 0.25 GB/s, page by page": (0.25e9, "single"),
    "cache writes 0.25 GB/s, 64 pages at a time": (0.25e9, "group"),
}


def pick(rows, case, **want):
    """The row of this case; the last one if there are several."""
    got = [r for r in rows if r["case"] == case and r["passed"] and r["planes"] == PLANES and r["stage"] in (None, 0) and r["att"] == 0 and "late_us" in r
           and all(r.get(k) == v for k, v in want.items())]
    assert got, f"no measurement of {case} {want}: run.py day"
    return got[-1]


def main():
    rows = json.loads((ROOT / "results/hbf_client_day.json").read_text())
    real = dict(tr_ns=2000, tprog_ns=75_000, max_prog=128)
    row = pick(rows, "refresh", times=1, **real)
    single = pick(rows, "cache", batch=1, **real)
    group = pick(rows, "cache", batch=GROUP, times=1, **real)
    erase = pick(rows, "erase", batch=GROUP)
    us = {"rows": row["late_us"] / PLANES, "single": single["late_us"] / single["times"], "group": group["late_us"] / GROUP}   # per page
    simple = {"rows": 2 * (75 - BUFFER_US) / PLANES, "single": 75 - BUFFER_US, "group": (75 - BUFFER_US) / GROUP}
    per_erase = erase["late_us"] - erase["tprog_ns"] / 1000                                     # a group of 64 blocks, at the tERS of that row
    out = {"measured_us": {"row of 128 pages rewritten": row["late_us"], "one page": round(us["single"], 1), "64 pages at a time": group["late_us"],
                           "64 blocks erased": round(per_erase, 1), "at tERS": erase["ters_ns"] / 1000}, "loads": {}}
    print(f"{'load per stack':46s} {'pages/s':>9s} {'planes busy':>12s} {'lost':>8s} {'simple':>8s} {'with erases of 3 ms':>20s} {'channels apart':>15s}")
    for name, (rate, how) in LOADS.items():
        pages = rate / CHANNELS / PAGE                                                          # per second and channel
        lost, plain = pages * us[how] / 1e6, pages * simple[how] / 1e6
        erases = pages / (GROUP * ROWS) * (per_erase + 3000 - erase["ters_ns"] / 1000) / 1e6    # each group of 64 blocks once per 1,024 rows
        busy = pages * 75e-6 / PLANES
        out["loads"][name] = dict(pages_per_s=round(pages), planes_programming=round(busy * PLANES, 3), share_of_plane_time=round(busy, 6),
                                  share_lost=round(lost, 6), share_lost_simple=round(plain, 6), share_lost_with_erases=round(lost + erases, 6),
                                  share_lost_apart=round(min(1, CHANNELS * (lost + erases)), 6),
                                  gbs_left=round(RATE * (1 - min(1, lost + erases)), 2))
        print(f"{name:46s} {pages:9.0f} {busy:12.3%} {lost:8.3%} {plain:8.3%} {lost + erases:20.3%} {min(1, CHANNELS * (lost + erases)):15.2%}")
    out["command"] = "python tb/hbf_client/cost.py"
    out["from"] = sorted({r["command"] for r in (row, single, group, erase)})
    (ROOT / "results/hbf_client_cost.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
