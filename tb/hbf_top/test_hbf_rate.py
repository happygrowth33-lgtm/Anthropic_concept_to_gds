"""Rate and latency of one complete channel, everything switched on -> results/hbf_top_rate.json.

The pages are written over the four ports first. Rate: beats that the host takes in a window in the middle of the traffic; the
link brings 192 bytes per ns. The first and the last tenth of the time do not count: the buffers fill and run empty.
"""
import json
import os
from pathlib import Path

import cocotb

import ref_top as ref
from host import BLK_LG, NP, PAGES, PL_LG, STAGES, Host, Read
from test_hbf_top import page_of, rows

EASY = os.environ.get("WR") == "easy"
OUT  = Path(os.environ["RESULTS"]) / "hbf_top_rate.json"
TR   = int(os.environ.get("TR", 2000))
LINK = 192


def note(**row):
    """One row per name, planes, stages and array time; the last run counts."""
    row = {**row, "planes": NP, "stages": STAGES, "tr_ns": TR, "command": os.environ["COMMAND"]}
    key = lambda r: (r["name"], r["planes"], r["stages"], r["tr_ns"])
    have = json.loads(OUT.read_text()) if OUT.exists() else []
    have = sorted([r for r in have if key(r) != key(row)] + [row], key=key)
    OUT.write_text("[\n" + ",\n".join(" " + json.dumps(r) for r in have) + "\n]\n")
    cocotb.log.info(f"RATE {row}")


async def filled(dut, **cfg):
    """A channel with one block of every plane written."""
    h = await Host(dut, cfg_tr=200, cfg_tprog=400 if EASY else 3000, cfg_ters=500 if EASY else 5000, **cfg).power_up()
    await h.enable()
    pages = rows(0, range(NP))
    await h.play(writes=[c for page in pages for c in h.unit(page, port=page & 3)])
    await h.check()
    await h.set(cfg_tr=TR, cfg_rate=LINK)
    return h, pages


def order(h, kind, pages):
    """The reads of the host: 4 KiB interleaved over the ports."""
    if kind == "stripe":
        return h.spread(pages, ports=(0, 1, 2, 3))
    if kind == "single":
        return h.spread(pages, style="single", ports=(0, 1, 2, 3), ids=0x3000)
    # runs of 4 x 59 pages that begin anywhere, as the experts of a model
    out = []
    n = 59 * 4
    for _ in range(len(pages) // n):
        first = h.rng.randrange((len(pages) - n) // 4) * 4
        out += pages[first:first + n]
    return h.spread(out, ports=(0, 1, 2, 3))


def rate(reads):
    """Bytes per ns between the end of the first and the beginning of the last tenth."""
    t = sorted(b[0] for c in reads for b in c.beats)
    a, b = t[0] + (t[-1] - t[0]) // 10, t[-1] - (t[-1] - t[0]) // 10
    return 64 * sum(a < x <= b for x in t) / (b - a), b - a


@cocotb.test()
async def rates(dut):
    h, pages = await filled(dut)
    for kind in ("stripe", "runs", "single"):
        for retry_host in (1, 0):
            if kind == "single" and retry_host == 0:
                continue
            await h.wr("RDCFG", 0x530 | retry_host)
            reads = order(h, kind, pages)
            s0 = int(dut.senses.value)
            await h.play(reads)
            senses = int(dut.senses.value) - s0
            gbs, window = rate(reads_done(h))
            await h.check()
            ideal = min(LINK, NP * 4096 / TR)
            note(name=f"rate {kind}, {'host' if retry_host else 'base die'} retries", gbs=round(gbs, 1), ideal=round(ideal, 1),
                 pages=len({c.addr >> 12 for c in reads}), reads=len(reads), senses=senses, window_ns=window)
            assert kind != "stripe" or gbs > 0.99 * ideal, gbs


def reads_done(h):
    """The commands since the last check with their answers."""
    h.log.step()
    return h.log.reads


@cocotb.test()
async def latency(dut):
    """One command at a time: from ARREADY to the first and the last beat, without the array time."""
    h, pages = await filled(dut)
    await h.set(cfg_rate=0)
    for retry_host in (1, 0):
        await h.wr("RDCFG", 0x530 | retry_host)
        for kind, n in (("4 KiB burst", 63), ("64 byte read", 0)):
            new, hit = [], []
            for page in h.rng.sample(pages, 24):
                p, k = h.rng.randrange(4), 0 if n else h.rng.randrange(64)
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
                reads.insert(h.rng.randrange(len(reads)), Read(h.rng.randrange(4), 0x3FFF, (1 << 8 if k & 1 else 0x350 << 8) | (4 if k & 1 else 0x20), k & 1, 2 if k & 1 else 6))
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


@cocotb.test(skip=EASY)
async def refresh_loss(dut):
    """What a refresh costs the reads: while they run, a second block of every plane is written again with KEEP, one page of all planes
    at a time. The loss is the time by which the reads end later."""
    h, pages = await filled(dut)
    tprog = 75_000
    await h.wr("BLKCFG", 0x21)
    h.mem.keep = True
    more = rows(1, range(NP), range(2))
    await h.play(writes=[c for page in more for c in h.unit(page, port=page & 3)])
    await h.check()
    took = {}
    for name in ("alone", "beside a refresh"):
        reads = order(h, "stripe", pages * 4)
        t = h.now()
        await h.play(reads, wait=False)
        await h.cycles(5000)
        if name != "alone":
            await h.set(cfg_tprog=tprog)
            for n in range(1):
                w = [c for page in more[n * NP:(n + 1) * NP] for c in h.unit(page, port=page & 3, data=h.mem.was[page][-1].what)]
                await h.play(writes=w, wait=False)
        await h.finished(writes=False)
        took[name] = h.now() - t
        await h.finished()
        await h.check()
        await h.set(cfg_tprog=3000)
    lost = took["beside a refresh"] - took["alone"]
    note(name="refresh with KEEP, one page of every plane at the same time", tprog_ns=tprog, read_time_alone_ns=took["alone"],
         read_time_beside_ns=took["beside a refresh"], lost_ns=lost, bytes=NP * 4096,
         s_per_day_for_the_channel=round(lost * (32 << 30) / (NP * 4096) * 1e-9, 2))
    assert lost < 1.3 * tprog
