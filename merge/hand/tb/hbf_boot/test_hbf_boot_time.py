"""Times at full size with the times of real core dies, simulated and calculated: from the end of reset to `run`, and from EN = 0 to
SHST = 2 with commands under way."""
import json
import os
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge
from cocotb.utils import get_sim_time

import ref_boot as rb
from test_hbf_boot import FROM_MARKS, GIVEN_UP, KEPT, KILL, LOST, MARK, NEWDEV, POKE, SZ, WARM, Bench, same

TR, TPROG, TERS, TUP, TRST = 2_000, 75_000, 3_000_000, 100_000, 10_000             # ns
WALK = 42_115                                       # cycles that the walk of hbf_blk takes, results/hbf_blk_times.json
CALM = 32                                           # parameters of hbf_boot
LIMIT = int(dict(p.split("=") for p in os.environ["HBF_PARAMS"].split(",")).get("LIMIT", 16_000_000))
STAGES = int(dict(p.split("=") for p in os.environ["HBF_PARAMS"].split(",")).get("STAGES", 4))


def calculated(kind):
    """From the states that are passed, in cycles of 1 ns."""
    way = 13                                                # a question from hbf_boot to hbf_boot_dat and the answer, all registers
    beat = way + 1 + 8 + 2 * STAGES + 4                     # ask for two words, on the way there and back
    word = way + 8 + 88 + 5                                 # eight messages of 72 bits, decoder step by step, look at it, judge it
    peek = way + beat + 2 * (way + 8 + 8) + 4               # two words, their cells are counted
    page = 2 * way + TR + 32 * beat + 64 * word
    ents = SZ.entries
    fix = lambda passes: SZ.np * sum((SZ.t + 1, SZ.h, SZ.h, SZ.t + 1)[p] * n for p, n in passes.items())
    t = TRST + (0 if kind == "warm" else TUP) + SZ.nt * page + WALK
    if kind in ("kept", "given up"):
        t += SZ.d * page + 2 * ents                         # an entry leaves the word and goes to the RAM
    if kind == "new":                                       # page 0 of the table blocks, then of every block
        t += SZ.nt * page + (SZ.t + 1) * (TR + SZ.np // 2 * (way + 6) + SZ.np * peek)
    t += fix({0: 6, 1: 7} if kind in ("kept", "warm") else {0: 6, 2: 8, 3: 7} if kind == "new" else {0: 6, 1: 7, 2: 8, 3: 7})
    if kind == "kept":                                      # new copy on another pair, then the old one is erased
        t += COPY + TERS
    return t


COPY = TERS + (SZ.d + 1) * (TPROG + 64 * 20)                # one copy of the tables
STOP = COPY + CALM + TRST + COPY                            # the copy that has just begun, everything quiet, RESET, the copy of the stop


def stop_of_a_channel(ters=TERS):
    """The longest that the rest of hbf_channel can have to do before it is quiet, by calculation only. 64 complete pages wait in
    hbf_wr_core (WRCFG), all for one plane, each the first of its block; an erase of a job is under way on this plane; 256 reads
    (BUCCAP.MQES), all of other pages of this plane, each with 8 levels. In ns, with the copies of hbf_boot."""
    return 64 * (ters + TPROG + 200) + ters + 256 * 8 * (TR + 700) + STOP + 2 * (ters - TERS)


def longest_ters():
    """In ms: with it such a stop still ends within the 500 ms of BUCCAP.TO."""
    return next(t / 1e6 for t in range(12_000_000, 0, -50_000) if stop_of_a_channel(t) <= 500e6)


def longest_start():
    """In ns, whatever planes are silent. A table plane costs LIMIT once. When the tables come from the factory marks every other pair costs
    LIMIT / 8 at most twice: one plane is silent and takes its partner along (test known_partner_lost), or both take commands and never give
    data. Before run at most one try for every table block that fails, two copies and an erase for every pair."""
    return (calculated("new") + SZ.nt * LIMIT + 2 * (SZ.np - SZ.nt) // 2 * (LIMIT // 8)
            + (SZ.nt + 2) * COPY + SZ.nt // 2 * TERS)


async def poke(b, plane, tables, num, stopped):
    cells = rb.cells_of(SZ, rb.entries_of(SZ, tables), num, stopped)
    for pg in range(SZ.d + 1):
        for k in range(32):
            await b.bk(POKE, SZ.page(SZ.t, pg, plane), cells[64 * pg + 2 * k] | cells[64 * pg + 2 * k + 1] << 576, k)


async def new_device(dut):
    b = Bench(dut, 5, cfg_tr=TR, cfg_tprog=TPROG, cfg_ters=TERS, cfg_trst_up=TUP, cfg_trst=TRST, cfg_walk=WALK, cfg_rber=round(1e-4 * 2**32))

    async def fresh():                                      # nothing has been touched yet
        dut.pwr_n.value = 1
        await b.tick(2)
    b.fresh = fresh
    return await b.start(power=False)


def keep(**rows):
    path = Path(os.environ["RESULTS"]) / "hbf_boot_times.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    row = old | {"planes": SZ.np, "blocks_per_plane": SZ.t + 1, "pages_of_a_block": 1 << SZ.blk_lg, "pages_of_a_copy": SZ.d + 1, "walk_us": WALK / 1e3,
                 "times_ns": {"tR": TR, "tPROG": TPROG, "tERS": TERS, "after_power_up": TUP, "after_RESET": TRST},
                 "command": os.environ["COMMAND"]} | rows
    path.write_text(json.dumps(row, indent=1) + "\n")


in_service = []                                             # the bench of start_times, when it is over


@cocotb.test()
async def start_times(dut):
    """New device, orderly stop, loss of power, reset, tables rebuilt; every one with 3 % bad blocks."""
    b = await new_device(dut)
    marks = {p: {x for x in range(SZ.t + 1) if b.rng.random() < 0.03 and (x != SZ.t or p >= SZ.nt)} for p in range(SZ.np)}
    for p, bad in marks.items():
        for x in bad:
            await b.bk(MARK, SZ.page(x, 0, p), 1)
    out, wrong = {}, []

    async def run(kind, st):
        t0 = get_sim_time("ns")
        await RisingEdge(dut.run)
        t = get_sim_time("ns") - t0
        await b.tick()
        assert int(dut.st_start.value) == st, (kind, int(dut.st_start.value))
        c = calculated(kind)
        out[kind] = {"simulated_us": round(t / 1e3, 1), "calculated_us": round(c / 1e3, 1)}
        dut._log.info(f"{kind}: run after {t / 1e3:.1f} us, calculated {c / 1e3:.1f} us; {int(dut.n_erase.value)} erases, "
                      f"{int(dut.n_prog.value)} programs of table blocks")
        if abs(t - c) > 0.1 * c:
            wrong.append((kind, t, c))

    dut.rst_n.value = 1
    await run("new", NEWDEV)
    new = b.tables()
    same(new, rb.new_tables(SZ, marks), "new device", True)
    await b.tick(1000)
    used = b.used()                                         # as after a while of service; the stop is not simulated
    for num, (kind, st) in ((9, ("given up", LOST)), (30, ("kept", KEPT))):
        await b.power_off(3)
        dut.pwr_n.value = 1
        await b.tick(2)
        for plane in (2, 3) if kind == "kept" else (4,):
            await poke(b, plane, used, num, int(kind == "kept"))
        await b.power_off(3)
        await b.power_on()
        await run(kind, st)
        same(b.tables(), used if kind == "kept" else rb.blanked(SZ, used), kind)
    await b.tick(5)
    await b.reset()
    await run("warm", WARM)
    same(b.tables(), used, "warm")
    keep(reset_to_run=out, longest_start_calculated_ms=round(longest_start() / 1e6, 1))
    in_service.append(b)
    assert not wrong, f"more than 10 % beside the calculation: {wrong}"
    assert longest_start() < 500e6, longest_start()


@cocotb.test()
async def stop_time(dut):
    """EN = 0 at the worst moment: a copy beside the traffic has just begun, both core-die channels erase and program, reads are under
    way. The copy of the stop is compared cell by cell."""
    if in_service:
        b = in_service[0]
        cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
        await b.tick(2)
        await b.reset()
    else:
        b = await new_device(dut)
        await b.power_on()
    await b.until("run")
    b.used()
    n = int(dut.n_erase.value)
    dut.dirty.value = 1
    await b.tick()
    dut.dirty.value = 0
    t0 = get_sim_time("ns")
    while int(dut.n_erase.value) == n:                      # the copy beside the traffic
        await b.tick(20)
        assert get_sim_time("ns") - t0 < 3 * STOP, "no copy beside the traffic"
    dut.cfg_hot.value = SZ.np
    b.set(cfg_wr_pm=999, cfg_rd_pm=999)
    await b.tick(300)
    busy = [j for j in range(SZ.np) if not int(dut.np_idle.value) >> j & 1]
    first = int(dut.st_copy.value)
    t0 = get_sim_time("ns")
    dut.stop_req.value = 1
    seen = {}
    for name, there in (("first copy ready", lambda: int(dut.st_copy.value) > first), ("quiet, own = 1", lambda: int(dut.own.value)),
                        ("stopped", lambda: int(dut.shst.value) == 2)):
        while not there():
            await b.tick(100)
            assert get_sim_time("ns") - t0 < 3 * STOP, f"{name} does not come, {seen}"
        seen[name] = round((get_sim_time("ns") - t0) / 1e3, 1)
    await b.tick()
    num, now = int(dut.st_copy.value), b.tables()
    want = rb.cells_of(SZ, rb.entries_of(SZ, now), num, 1)
    planes = [j for j, c in (await b.copies()).items() if c == (num, 1)]
    dut._log.info(f"stop: {seen} us, calculated {STOP / 1e3:.1f} us; {len(busy)} planes were busy, {int(dut.n_wr.value)} erases and programs and "
                  f"{int(dut.n_rd.value)} reads beside the tables, copy {num} on planes {planes}")
    keep(stop={"simulated_us": seen["stopped"], "calculated_us": round(STOP / 1e3, 1), "steps_us": seen, "planes_busy_at_the_request": len(busy),
               "whole_channel_calculated_ms": round(stop_of_a_channel() / 1e6, 1),
               "longest_tERS_for_500_ms": longest_ters()})
    assert planes and int(dut.st_safe.value) and len(busy) >= 4
    for j in planes:
        for pg in range(SZ.d + 1):
            assert await b.page_cells(SZ.page(SZ.t, pg, j)) == want[64 * pg:64 * pg + 64], f"page {pg} of the copy on plane {j}"
    assert abs(seen["stopped"] * 1e3 - STOP) < 0.1 * STOP and stop_of_a_channel() < 500e6, (seen, STOP)


if __name__ == "__main__":                      # the calculation alone, in us, for the sizes in HBF_PARAMS
    print({k: round(calculated(k) / 1e3, 1) for k in ("new", "given up", "kept", "warm")}
          | {"one copy": round(COPY / 1e3, 1), "stop at the worst moment": round(STOP / 1e3, 1), "longest start, any planes silent": round(longest_start() / 1e3, 1),
             "stop of a whole channel, longest": round(stop_of_a_channel() / 1e3, 1)}, "longest tERS for a stop within 500 ms:", longest_ters(), "ms")
