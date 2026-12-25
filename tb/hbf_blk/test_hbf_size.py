"""Full size, 128 planes with 64 + 4 blocks: how long everything takes. All in cycles (1 ns) -> results/hbf_blk_times.json.

The model of bench.py checks every step here as well.
"""
import fcntl
import json
import os
from pathlib import Path

import cocotb

from bench import (ASK, CLEAR, DONE, ERASE, ERFAIL, FAIL, NB, NP, NX, OPEN, PAGES, SPARES, SWAP, WAIT_EV, ZB, ZONES, Bench, need, num)

SAID = {}


def keep(**rows):
    """Adds to the results of the other tests; `cycles` and what it is."""
    SAID.update(rows)
    path = Path(os.environ["RESULTS"]) / "hbf_blk_times.json"
    if NP < 128 or os.environ.get("PLUS"):
        return
    with open(path, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        all_rows = json.loads(f.read() or "{}") | rows
        all_rows["command"] = "python tb/hbf_blk/run.py size PL_LG=7"
        f.truncate(0)
        f.write(json.dumps(all_rows, indent=1) + "\n")


async def timed(t, cond, what, limit=100000):
    t0 = t.k
    await t.until(cond, what, limit)
    return t.k - t0


@cocotb.test()
async def walk_and_bitmap(dut):
    t = await Bench(dut).start()
    keep(walk_cycles=t.walk_took)
    longest = 0
    for idx in range(max(1, NP * NB // 512)):
        t.bm_new = idx
        await t.cycle(2)
        longest = max(longest, 2 + await timed(t, lambda: t.bm is None and t.bm_new is None, "bm_ack"))
    keep(bitmap_512_bits_cycles_at_rest=longest)
    dut._log.info("%s", SAID)


@cocotb.test()
async def questions(dut):
    """Every kind of question of the write path: with nothing else to do, then with everybody else asking all the time."""
    t = await Bench(dut, wls=1, keep=1, lost_limit=2).start()
    m = t.m

    async def every_kind(p, b0):
        for b in (b0, b0 + 1):
            await t.write(b, p, 0)
            await t.write(b, p, 1)
        await t.question(ASK, b0, p, 2)
        await t.write(b0, p, 2, fail=1)
        await t.question(ASK, b0, p, 3)
        await t.write(b0, p, 0, erfail=1)                   # with KEEP
        await t.write(b0 + 1, p, 0)
        for _ in range(SPARES + 2):                         # until nothing is left
            await t.write(b0 + 1, p, 0, fail=1)
        for g in range(PAGES if PAGES <= 8 else 3):
            await t.write(b0 + 2, p, g)

    names = {ASK: "ASK", OPEN: "OPEN", DONE: "DONE", FAIL: "FAIL", ERFAIL: "ERFAIL"}
    for p in (0, 5, NP - 1):
        await every_kind(p, 10)
    # wb_valid -> wa_valid; one cycle for wb_ready is in it
    keep(**{f"answer_{names[op]}_{'page_0' if g else 'other_page'}_cycles_at_rest": max(v) for (op, g), v in sorted(t.latency.items())})
    t.latency.clear()
    busy, asked, maps = [0], [None], []

    def crowd():
        """Lost pages, reads over the limit, a swap, a Secure Erase, a bitmap and an entry for the registers, all the time."""
        r = t.rng
        p = r.randrange(NP)
        if r.random() < 0.002:                              # far more often than pages are ever lost
            t.ue_q[p & 1].append((r.randrange(NB), p, 0))
        if t.bm is None and t.bm_new is None:
            if asked[0]:
                maps.append(t.k - asked[0])
            t.bm_new, asked[0] = r.randrange(max(1, NP * NB // 512)), t.k
        if t.bq is None and t.bq_new is None:
            t.bq_new = (r.randrange(NB), p)
        if t.job is None and m.job_s is None:
            t.job = (SWAP, 30, 31, 0) if busy[0] & 1 else (CLEAR, 0, 0, 1 << 30)
            busy[0] += 1
        elif t.job is None and m.job_e is None:
            t.job = (ERASE, 0, 0, 1 << 29)
        for c in range(2):
            if len(t.evq[c]) < 2:
                q = 2 * r.randrange(NP // 2) + c
                t.evq[c].append((1, q, m.e[1, q].phys))

    cycle = t.cycle

    async def crowded(n=1):
        for _ in range(n):
            crowd()
            await cycle()

    t.cycle = crowded
    for p in range(8, 14):
        await every_kind(p, 20)
    t.cycle = cycle
    keep(bitmap_512_bits_cycles_when_busy=max(maps))
    keep(**{f"answer_{names[op]}_{'page_0' if g else 'other_page'}_cycles_when_busy": max(v) for (op, g), v in sorted(t.latency.items())})
    await t.until(lambda: m.job_e is None and m.job_s is None and t.job is None, "the end of the jobs", 400000)
    await t.cycle(100)
    t.numbers()
    dut._log.info("%s", SAID)


@cocotb.test()
async def erase_and_swap(dut):
    """Zone swap, then a Secure Erase of 4 of the 32 zones. Nothing is written yet and nobody knows what is in the arrays, so
    every block of every plane is erased; the same command a second time finds nothing to do."""
    t = await Bench(dut).start()
    m = t.m
    t0 = t.k
    need(await t.job_done(SWAP, 3, 9) == 0, "swap")
    keep(zone_swap_cycles=t.k - t0)
    gaps, ended = [], {}

    def go(p, n):
        if p in ended:
            gaps.append(t.k - ended[p])
        at = max(t.k + 3000, t.ev_at[p] + WAIT_EV)          # 3 us in place of 3 ms
        t.ed_todo.append((at, p, 0))
        ended[p] = at

    t.er_go = go
    t0 = t.k
    await t.job_done(ERASE, zones=0xF, wait=False)
    await t.until(lambda: m.job_e, "start")
    first = await timed(t, lambda: not m.job_e["todo"], "the first part")
    await t.until(lambda: ERASE in t.done, "the end", 400000)
    n = len(t.erased)
    keep(secure_erase_first_part_cycles_per_zone=round(first / 4), secure_erase_erases=n, secure_erase_gap_between_erases_of_a_plane_cycles=max(gaps),
         secure_erase_cycles_with_erases_of_3000_cycles=t.k - t0)
    need(t.done[ERASE][0] == 0 and n == NP * NX, "status or number of erases")
    t0 = t.k
    need(await t.job_done(ERASE, zones=0xF) == 0 and len(t.erased) == n, "second Secure Erase")
    keep(secure_erase_nothing_to_do_cycles=t.k - t0)
    dut._log.info("%s", SAID)
