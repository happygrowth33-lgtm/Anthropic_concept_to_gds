"""Rate and latency of one complete channel, everything switched on -> results/hbf_top_rate.json.

16 pages of one block of every plane are written over the four ports first. Rate: beats that the host takes in a window in the middle
of the traffic; the link brings 192 bytes per ns. The first and the last tenth of the time do not count: the buffers fill and run
empty. The host has 64 reads per port under way at most, as many as the link hands on (BUCCAP.MOCS = 256 commands per channel).
"""
import json
import os
from pathlib import Path

import cocotb

import ref_top as ref
from host import BLK_LG, NP, PAGES, PL_LG, STAGES, Host, Read
from test_hbf_top import page_of, rows

OUT  = Path(os.environ["RESULTS"]) / "hbf_top_rate.json"
TR   = int(os.environ.get("TR", 2000))
LINK = 192
OPEN = 64


def note(**row):
    """One row per name, planes, stages and array time; the last run counts."""
    row = {**row, "planes": NP, "stages": STAGES, "tr_ns": TR, "command": os.environ["COMMAND"],
           "sources": os.environ["SOURCES"], "rtl": os.environ["CIRCUITS"]}
    key = lambda r: (r["name"], r["planes"], r["stages"], r["tr_ns"], str(r.get("open_reads_per_port")))
    have = json.loads(OUT.read_text()) if OUT.exists() else []
    have = sorted([r for r in have if key(r) != key(row)] + [row], key=key)
    OUT.write_text("[\n" + ",\n".join(" " + json.dumps(r) for r in have) + "\n]\n")
    cocotb.log.info(f"RATE {row}")


async def filled(dut, **cfg):
    """A channel with 16 pages in every plane, after the tables have been copied: hbf_boot borrows planes for that,
    twice after a start and then every 4.9 hours."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=100, cfg_ters=200, **cfg).power_up()
    await h.enable()
    await h.tables_saved()
    await h.set(cfg_tprog=600, cfg_ters=900)
    pages = rows(0, range(NP), range(min(PAGES, 16)))
    await h.play(writes=[c for page in pages for c in h.unit(page, port=page & 3)])
    await h.check()
    await h.set(cfg_tr=TR, cfg_rate=LINK, cfg_r_cmds=OPEN)
    return h, pages


def order(h, kind, pages):
    """The reads of the host, spread over the ports, with IDs in turn: a command whose ID is still in use waits for the older one."""
    if kind == "runs":                                          # of 4 x 59 pages that begin anywhere, as the experts of a model
        n, runs = 59 * 4, []
        for _ in range(len(pages) // n):
            first = h.rng.randrange((len(pages) - n) // 4) * 4
            runs += pages[first:first + n]
        pages = runs
    out = h.spread(pages, style="single" if kind == "single" else "burst")
    for i, c in enumerate(out):
        c.id = i % 0x3000
    return out


def rate(reads):
    """Bytes per ns between the end of the first and the beginning of the last tenth."""
    t = sorted(b[0] for c in reads for b in c.beats)
    a, b = t[0] + (t[-1] - t[0]) // 10, t[-1] - (t[-1] - t[0]) // 10
    return 64 * sum(a < x <= b for x in t) / (b - a), b - a


@cocotb.test()
async def rates(dut):
    h, pages = await filled(dut)
    for kind, retry_host, n in (("stripe", 1, OPEN), ("stripe", 0, OPEN), ("runs", 1, OPEN), ("runs", 0, OPEN),
                                ("single", 1, OPEN), ("single", 1, 0)):
        await h.wr("RDCFG", 0x530 | retry_host)
        await h.set(cfg_r_cmds=n)
        reads = order(h, kind, pages if kind != "single" else pages[:NP if n else 8 * NP])
        s0 = int(dut.senses.value)
        await h.play(reads)
        senses = int(dut.senses.value) - s0
        gbs, window = rate(reads_done(h))
        await h.check()
        ideal = min(LINK, NP * 4096 / TR)
        note(name=f"rate {kind}, {'host' if retry_host else 'base die'} retries", gbs=round(gbs, 1), ideal=round(ideal, 1),
             open_reads_per_port=n or "no limit", pages=len({c.addr >> 12 for c in reads}), reads=len(reads), senses=senses, window_ns=window)
        assert kind == "single" or gbs > 0.99 * ideal, gbs


def reads_done(h):
    """The commands since the last check with their answers."""
    h.log.step()
    return h.log.reads


@cocotb.test()
async def latency(dut):
    """One command at a time: from ARREADY to the first and the last beat, without the array time."""
    h, pages = await filled(dut)
    await h.set(cfg_rate=0)
    fresh = h.rng.sample(pages, 4 * 24)                         # none of them has been read before
    for retry_host in (1, 0):
        await h.wr("RDCFG", 0x530 | retry_host)
        for kind, n in (("4 KiB burst", 63), ("64 byte read", 0)):
            new, hit = [], []
            for _ in range(24):
                page, p, k = fresh.pop(), h.rng.randrange(4), 0 if n else h.rng.randrange(64)
                for out in (new, hit):
                    c = Read(p, h.rng.randrange(0x3000), page << 12 | k << 6, n)
                    await h.play([c])
                    out.append(c)
            await h.check()
            for name, cs, tr in (("from the array", new, TR), ("page is in a buffer", hit, 0)):
                f, la = [c.beats[0][0] - c.t - tr for c in cs], [c.beats[-1][0] - c.t - tr for c in cs]
                note(name=f"latency {kind}, {name}, {'host' if retry_host else 'base die'} retries",
                     first_beat_ns=[min(f), max(f)], last_beat_ns=[min(la), max(la)],
                     meaning="cycles of 1 ns from AR accepted to the beat, without tR, smallest and largest of 24")


@cocotb.test()
async def beside_registers(dut):
    """Registers over the sideband and logs over the main band cost no read rate."""
    h, pages = await filled(dut)
    for name in ("alone", "with registers and logs"):
        reads = order(h, "stripe", pages)
        if name != "alone":
            for k in range(48):
                addr = 1 << 8 | 4 if k & 1 else 0x350 << 8 | 0x20           # a log page, a register
                reads.insert(h.rng.randrange(len(reads)), Read(h.rng.randrange(4), 0x3FFF, addr, k & 1, 2 if k & 1 else 6))
        await h.play(reads, wait=False)
        n = 0
        while name != "alone" and int(dut.busy_r.value):
            assert await h.rd("STAT") & 3 == 3
            n += 1
        await h.finished()
        await h.flushed()
        flash = [c for c in reads_done(h) if c.user & 3 == 0]
        gbs, window = rate(flash)
        await h.check()
        note(name=f"rate stripe {name}", gbs=round(gbs, 1), ideal=LINK, window_ns=window, register_reads=n, admin=len(reads) - len(flash))
        assert gbs > 0.985 * LINK, gbs


@cocotb.test()
async def refresh_loss(dut):
    """What a refresh costs the reads: while they run at full rate, one page of every plane is written again with KEEP, as many planes
    at the same time as the write path takes. The loss is the time by which the reads end later. (Page 0, which has to erase
    a block first, comes once in 1024 pages; it is not in this number.)"""
    h, pages = await filled(dut)
    tprog = 75_000
    await h.wr("BLKCFG", 0x21)
    h.mem.keep = True
    more = rows(1, range(NP), range(3))
    await h.play(writes=[c for page in more for c in h.unit(page, port=page & 3)])
    await h.check()

    def again(n):
        return [c for page in more[n * NP:(n + 1) * NP] for c in h.unit(page, port=page & 3, data=h.mem.was[page][-1].what)]
    await h.play(writes=again(0))
    await h.check()
    took = {}
    for name in ("alone", "beside a refresh"):
        reads = order(h, "stripe", pages * 2)
        t = h.now()
        await h.play(reads, wait=False)
        await h.cycles(5000)
        n = len(h.dies)
        if name != "alone":
            await h.set(cfg_tprog=tprog)
            await h.play(writes=again(1), wait=False)
        await h.finished(writes=False)
        took[name] = h.now() - t
        await h.finished()
        await h.check()
    lost = took["beside a refresh"] - took["alone"]
    note(name="refresh with KEEP beside reads, one page of every plane", tprog_ns=tprog, planes_at_a_time=h.together(n, length=tprog),
         read_time_alone_ns=took["alone"], read_time_beside_ns=took["beside a refresh"], lost_ns=lost, bytes=NP * 4096,
         s_per_day_for_the_channel=round(lost * (32 << 30) / (NP * 4096) * 1e-9, 2))
    assert lost < 2.2 * tprog
