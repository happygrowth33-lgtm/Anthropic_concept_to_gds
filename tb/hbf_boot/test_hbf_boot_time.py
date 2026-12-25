"""Time from the end of reset to `run` at full size with the times of real core dies, simulated and calculated."""
import json
import os
from pathlib import Path

import cocotb
from cocotb.triggers import RisingEdge
from cocotb.utils import get_sim_time

import ref_boot as rb
from test_hbf_boot import FROM_MARKS, GIVEN_UP, KEPT, KILL, LOST, MARK, NEWDEV, POKE, SZ, WARM, Bench, same

TR, TPROG, TERS, TUP, TRST = 2_000, 75_000, 3_000_000, 100_000, 10_000             # ns
WALK = 42_115                                       # cycles that the walk of hbf_blk takes, results/hbf_blk_times.json
STAGES = int(dict(p.split("=") for p in os.environ["HBF_PARAMS"].split(",")).get("STAGES", 4))


def calculated(kind):
    """From the states that are passed, in cycles of 1 ns."""
    beat = 1 + 8 + 2 * STAGES + 4                           # ask for two words, on the way there and back
    word = 9 + 5                                            # decoder, look at it, judge it
    page = TR + 32 * beat + 64 * word
    ents = SZ.entries
    fix = lambda passes: SZ.np * sum((SZ.t + 1, SZ.h, SZ.h, SZ.t + 1)[p] * n for p, n in passes.items())
    t = TRST + (0 if kind == "warm" else TUP) + SZ.nt * page + WALK
    if kind in ("kept", "given up"):
        t += SZ.d * page + 2 * ents                         # an entry leaves the word and goes to the RAM
    if kind == "new":                                       # page 0 of the table blocks, then of every block
        t += SZ.nt * page + (SZ.t + 1) * (TR + SZ.np // 2 * 6 + SZ.np * (beat + 8 + 10))
    t += fix({0: 6, 1: 7} if kind in ("kept", "warm") else {0: 6, 2: 8, 3: 7} if kind == "new" else {0: 6, 1: 7, 2: 8, 3: 7})
    if kind == "kept":                                      # new copy on another pair, then the old one is erased
        t += 2 * TERS + (SZ.d + 1) * (TPROG + 64 * 20)
    return t


async def poke(b, plane, tables, num, stopped):
    cells = rb.cells_of(SZ, rb.entries_of(SZ, tables), num, stopped)
    for pg in range(SZ.d + 1):
        for k in range(32):
            await b.bk(POKE, SZ.page(SZ.t, pg, plane), cells[64 * pg + 2 * k] | cells[64 * pg + 2 * k + 1] << 576, k)


@cocotb.test()
async def start_times(dut):
    """New device, orderly stop, loss of power, reset, tables rebuilt; every one with 3 % bad blocks."""
    b = Bench(dut, 5, cfg_tr=TR, cfg_tprog=TPROG, cfg_ters=TERS, cfg_trst_up=TUP, cfg_trst=TRST, cfg_walk=WALK, cfg_rber=round(1e-4 * 2**32))

    async def fresh():                                      # nothing has been touched yet
        dut.pwr_n.value = 1
        await b.tick(2)
    b.fresh = fresh
    await b.start(power=False)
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
    row = {"planes": SZ.np, "blocks_per_plane": SZ.t + 1, "pages_of_a_copy": SZ.d + 1, "walk_us": WALK / 1e3,
           "times_ns": {"tR": TR, "tPROG": TPROG, "tERS": TERS, "after_power_up": TUP, "after_RESET": TRST}, "reset_to_run": out,
           "command": os.environ["COMMAND"]}
    path = Path(os.environ["RESULTS"]) / "hbf_boot_times.json"
    path.write_text(json.dumps(row, indent=1) + "\n")
    assert not wrong, f"more than 10 % beside the calculation: {wrong}"
