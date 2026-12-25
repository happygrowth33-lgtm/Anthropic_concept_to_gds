"""A day in the life of one HBF channel: the firmware (host.py) does its work through the ports while the experts stream.

Function, every beat of the experts compared, a new device each time:
  CASE=first   start, load of all experts, orderly stop: the core dies with which the price cases and test_experts.py begin
  CASE=life    new device, load block by block, all blocks rewritten while they are read, a page that is lost and comes back
               from its copy, programs that fail, blocks that were read too often, orderly stop, power off and on;
               PARTS=refresh,loss,fail,worn,night: only these
  CASE=later   answers after which the reader has to ask again: pages half written, flash stopped and started, too hot
  CASE=mixed   the control processor reads, writes and asks for logs and registers all the time, with a slow memory; the core
               dies do not take every command at once
  CASE=greedy  it reads as much as it can: the experts still get their share
  CASE=crowded the channel takes fewer pages at a time than the driver sends        CASE=stages  many reads need another try
Price of the work, one row each: how much longer do the experts take, how long does a page take
  CASE=base     nothing                                          CASE=refresh  N rows of pages read and written again
  CASE=cache    N times BATCH new pages, a start every EVERY us  CASE=erase    the first BATCH pages of new blocks
  CASE=tables   one program fails: its block is out of use, and the channel saves its tables twice
  RATE=<reads per us>: no experts, but reads of the control processor that jump about in the flash
  TPROG, TERS in ns, MAXP and MAXE: planes that may program and erase at a time; LAYERS, EXPERTS, ATT, STAGE as in test_experts
"""
import json

import cocotb
import host as fw
import m4
import numpy as np
from npu import CASE, IMAGE, LANES, LINK, PAGES, PARAMS, WORK, Npu, each
from port import channel

KINDS = m4.PACK or 2
USED = (KINDS - 1) * m4.PITCH * 4 + PAGES               # pages of the image up to the end of the last expert


def C(name, default):
    return type(default)(CASE.get(name, default))


def image(page):
    """Beat of the NPU's memory with the good copy of a page of the flash."""
    return page % IMAGE * 64


def say(npu, row):
    npu.d._log.info("ROW " + " ".join(f"{k}={v}" for k, v in row.items() if k != "host"))


@cocotb.test()
async def day(dut):
    npu, case = Npu(dut), C("CASE", "")
    out = await FUNCTION.get(case, price)(npu)
    rows = [dict(case=case, model=m4.MODEL, planes=4 << PARAMS["BANK_LG"]) | row for row in out]
    (WORK / "row.json").write_text(json.dumps(rows))
    if case in FUNCTION:
        for row in rows:
            say(npu, row)


async def up(npu, images=1, open_rows=0, start={}, **cfg):
    """From power-up to the first expert."""
    await npu.start(**{**dict(cfg_kinds=KINDS, cfg_pitch=m4.PITCH, cfg_tprog=C("TPROG", 75_000), cfg_ters=C("TERS", 3_000_000)), **cfg})
    await npu.load_x()
    return await channel(npu, images, open_rows, **start)


async def stream(npu, layers, experts, right=True, layer_us=None):
    """One stream from the start; every beat has to be right unless a loss is expected."""
    d = npu.d
    ran = await npu.stream(layers, experts)
    row = await npu.measure()
    if right:
        assert row["lost"] == 0 and int(d.n_fatal.value) == 0, f"{row['lost']} pages lost, last code {int(d.ev_code.value):x}"
        row["checked"] = npu.results(layers, experts, KINDS)
    gaps = (layers - 1) * npu.cfg["cfg_att"]
    row["ideal_us"] = round((ran["pages"] * 4096 / LINK + gaps) / 1000, 1)
    row["took_us"] = round((int(d.t_last.value) - int(d.t_first.value)) / 1000, 1)
    row["finish_us"] = ran["finish_us"]
    return row


def brief(row):
    return {k: row[k] for k in ("gbs", "took_us", "ideal_us", "later", "retries", "lost") if k in row}


# ---------------------------------------------------------------- function
async def first(npu):
    """The first day of a device: start, load of all experts, stop. The other simulations begin with what the core dies hold then."""
    d, t, short = npu.d, [0], dict(cfg_tprog=1000, cfg_ters=2000)
    host = await up(npu, **short)
    t.append(int(d.now.value))
    await host.stop(poll_us=1)
    t.append(int(d.now.value))
    return [dict(tprog_ns=1000, ters_ns=2000, blocks_per_plane=host.blocks, pages_per_block=host.rows, pages=IMAGE, start_and_load_us=round(t[1] / 1000, 1),
                 stop_us=round((t[2] - t[1]) / 1000, 1), host=host.story)]


class Dies:
    """Physical places of pages, from the log of the core dies. Counts on the driver writing the blocks in turn."""

    def __init__(self, npu, host):
        self.npu, self.h, self.at = npu, host, {}

    def follow(self, blocks):
        """After all `blocks` have been written completely, one after the other, by the last things that happened."""
        h, seen = self.h, {}
        for ln in self.npu.new("nand.log"):
            w = ln.split()
            if w[0] == "P" and w[3] == "0":
                block, row, plane = int(w[2]) // (h.rows * h.planes), int(w[2]) // h.planes % h.rows, int(w[2]) % h.planes
                if block < h.blocks + PARAMS["SPARES"]:                  # not the saved tables
                    seen.setdefault((row, plane), []).append(block)
        for (row, plane), went in seen.items():
            for b, phys in zip(blocks, went[-len(blocks):]):
                self.at[b, row, plane] = phys

    async def spoil(self, page, bad=1):
        """The cells in which this page of the host lies now cannot be corrected at any level; bad = 0: they can again."""
        h = self.h
        block, row, plane = page // (h.rows * h.planes), page // h.planes % h.rows, page % h.planes
        await self.npu.set(bk_valid=1, bk_op=4, bk_page=(self.at[block, row, plane] * h.rows + row) * h.planes + plane, bk_data=bad)
        await self.npu.set(bk_valid=0)
        return self.at[block, row, plane]


async def life(npu):
    """All that the firmware has to be able to do, in order. Times of the core dies are short here."""
    d, layers, n, parts = npu.d, C("LAYERS", 1), C("EXPERTS", KINDS), C("PARTS", "refresh,loss,fail,worn,night").split(",")
    host = await up(npu, cfg_tprog=C("TPROG", 5000), cfg_ters=C("TERS", 10_000))
    port, dies = host.p, Dies(npu, host)
    blocks = list(range(-(-IMAGE // (host.rows * host.planes))))
    dies.follow(blocks)
    row = dict(blocks=len(blocks), start=fw.START[await port.reg(fw.STAT) >> 10 & 7], plain=brief(await stream(npu, layers, n)))

    async def streams_while(job):
        """Streams, one after the other, as long as the firmware is at work, and one afterwards."""
        n_stream, more = 0, True
        while more:
            more = not job.done()
            await npu.again()
            await stream(npu, layers, n)
            n_stream += 1
        await job
        return n_stream

    async def all_anew():
        for b in blocks:
            await host.refresh(b)

    if "refresh" in parts:          # every block written again while it is read
        row["streams_during_refresh"] = await streams_while(cocotb.start_soon(all_anew()))
        assert not port.irq() and not any("again" in x for x in host.story), f"trouble without a reason: {host.story}"
        dies.follow(blocks)

    if "loss" in parts:             # two pages of a block are lost. The reader meets one of them, the driver the other
        page = C("LOSE", (KINDS - 1) * m4.PITCH * 4 + 5)
        other = IMAGE - host.planes + page % host.planes                # of the last row: no expert has it
        assert other >= USED and page // (host.rows * host.planes) == other // (host.rows * host.planes)
        phys = await dies.spoil(page)
        assert await dies.spoil(other) == phys
        await npu.again()
        got = await stream(npu, layers, n, right=False)
        times = int(d.n_fatal.value)
        assert got["lost"] == times == layers * n // KINDS and int(d.ev_code.value) == fw.R_LOST and int(d.ev_page.value) == page
        if LANES:
            assert 0 < int(d.n_wrong.value) <= 64 * times
        for pg, count in ((page, times), (other, 1)):                   # the second one shows up while the block is written anew
            assert port.irq(), f"no interrupt after page {pg:x} was lost"
            cause, log = await host.service()
            assert cause == 1 << fw.C_LOST | 1 << fw.C_WORN, f"causes {cause:x}"
            assert [(*e[1:4], e[5]) for e in log] == [(fw.E_READ, 4, 0, pg)] * count, f"log {log}"
            row["phys_block_in_log"] = dict(real=phys, log=log[0][4])   # hbf_log does not know it for pages that were read
        assert not port.irq() and not host.lost, "the interrupt stays"
        assert await port.reg(fw.BLOCKS) >> 16 == 1, "a block that has lost two pages is still in use"
        await port.read(other << 12, host.scratch, 1)
        assert await port.beats(host.scratch, 64) == await port.beats(image(other), 64), "the page has other contents now"
        await npu.again()
        row["after_loss"] = brief(await stream(npu, layers, n))

    if "fail" in parts:             # programs and erases that fail: written again elsewhere, reads never notice
        await npu.set(cfg_pfail_pm=C("PFAIL", 12))
        row["streams_during_failures"] = await streams_while(cocotb.start_soon(all_anew()))
        await npu.set(cfg_pfail_pm=0)
        cause, log = await host.service()
        failed = [e for e in log if e[1] in (fw.E_PROG, fw.E_ERASE)]
        assert failed and cause >> fw.C_PROG & 1, f"no program has failed: {cause:x}, {log}"
        row["failed"] = len(failed)

    if "worn" in parts:             # blocks that were read too often are written again
        async def table():
            return [x for b in blocks for x in await host.table(b, 0, host.planes)]
        # above what has been counted so far: a block that is beyond a new limit already is reported at every 64th read only
        limit, worn = C("RDLIM", max(x["reads"] for x in await table()) + 12), 0
        await port.reg(fw.RDLIM, limit)
        for _ in range(4):
            await npu.again()
            await stream(npu, layers, n)
        assert port.irq() and any(x["over"] for x in await table()), "no interrupt after many reads"
        for _ in range(5):
            if port.irq():
                cause, log = await host.service()
                assert cause == 1 << fw.C_WORN and all(e[1] == fw.E_WORN for e in log), f"causes {cause:x}, log {log}"
                worn += len(log)
        left = [x for x in await table() if x["over"] or x["reads"] > limit]
        assert not port.irq() and not left, f"worn blocks are left, limit {limit}: {left}"
        await port.reg(fw.RDLIM, 500_000)
        row["worn_blocks"] = worn
        await npu.again()
        row["after_wear"] = brief(await stream(npu, layers, n))

    if "night" in parts:            # a block that is only half full, then the end of the day: stop, power off, power on
        free = blocks[-1] + 1
        await host.load(free, lambda r: image(host.page(0, r)), rows=2)
        await host.refresh(free)
        table = await host.table(free, 0, host.planes)
        assert all(x["next"] == 2 and not x["keep"] for x in table), f"the rewrite of the half-full block has not ended: {table}"
        await host.stop()
        await npu.set(pwr_n=0, hbf_rst_n=0)
        await port.wait(2)
        await npu.set(pwr_n=1, hbf_rst_n=1)
        start = await host.start()
        assert start == 3, f"start after a stop: {fw.START[start]}"
        await npu.again()
        row["next_day"] = brief(await stream(npu, layers, n))
        bad = await host.put(host.page(free, 2), image(host.page(0, 2)), host.planes)
        assert not bad, f"the half-full block does not go on: {bad}"
        await host.p.read(host.page(free, 0) << 12, host.scratch, 3 * 4)
        assert await port.beats(host.scratch, 3 * 4 * 64) == await port.beats(0, 3 * 4 * 64), "the half-full block has other contents"
    row["host"] = host.story
    return [row]


async def later(npu):
    """Answers that mean `not now`. The reader asks again every 4 us; nothing may be lost, and nothing asked in vain for long."""
    d, layers, n = npu.d, C("LAYERS", 1), C("EXPERTS", KINDS)
    host = await up(npu, open_rows=1, start=dict(keep=0))
    port, rows = host.p, []

    # nobody has begun to write the last eight pages of the last expert: 0x7 is final, the reader does not ask again
    last = USED - 8
    first = IMAGE - host.planes
    for a, k in ((first, last - first), (USED, IMAGE - USED)):
        if k:
            assert not await host.put(a, image(a), k)
    got = await stream(npu, layers, n, right=False)
    assert got["lost"] == int(d.n_fatal.value) == 8 * layers * n // KINDS and int(d.ev_code.value) == fw.R_BLANK and got["later"] == 0
    await npu.again()

    # 1. these pages are being written when the reader comes: 0xA
    # 16 halves, one every 10 us, in the order 0a 4b 1a 5b 2a 6b 3a 7b, then 4a 0b 5a 1b 6a 2b 7a 3b. The reader needs 58 us
    # to get there: all of them have begun, none is whole
    gap = C("GAP", 10_000)
    job = cocotb.start_soon(port.write(last << 12, image(last), 16, step=9 * 2048, len=31, span=8 << 12, gap=gap))
    await port.wait(2 * gap / 1000)
    got = await stream(npu, layers, n)
    assert set(await job) == {(0, 0)} and got["later"] > 0
    rows.append(dict(what="pages half written when the reader comes", **got))

    # 2. the flash is stopped and started again in the middle of a layer: 0x2. Both save the tables, here with short times
    await npu.set(cfg_tprog=2000, cfg_ters=5000)
    async def stop_and_go():
        await port.wait(C("AT", 20))
        t = int(d.now.value)
        await host.stop(poll_us=1)
        t1 = int(d.now.value)
        await port.wait(C("OFF", 20))
        await host.resume()
        return (t1 - t) / 1000, (int(d.now.value) - t) / 1000
    await npu.again()
    job = cocotb.start_soon(stop_and_go())
    got = await stream(npu, layers, n)
    stop_us, off_us = await job
    assert got["later"] > 0
    rows.append(dict(what="flash stopped and started", stop_us=round(stop_us, 1), off_us=round(off_us, 1), **got))

    # 3. too hot: 0x9, then the ready signals go low until it is cooler
    async def heat():
        await port.wait(C("AT", 20))
        await npu.set(tj=202)                                           # 101 C
        await port.wait(C("HOT", 30))
        await npu.set(tj=140)
    await npu.again()
    job = cocotb.start_soon(heat())
    got = await stream(npu, layers, n)
    await job
    assert got["later"] > 0
    rows.append(dict(what=f"severe throttling for {C('HOT', 30)} us", **got))
    cause = await port.reg(fw.ISTAT) & await port.reg(fw.IMASK)
    assert cause == 1 << fw.C_HEAT, f"causes {cause:x}"
    return rows


async def mixed(npu):
    """Everything at the same time through the glue, answers of the control processor held up at random."""
    d, layers, n = npu.d, C("LAYERS", 1), C("EXPERTS", KINDS)
    host = await up(npu, cfg_tprog=C("TPROG", 5000), cfg_ters=C("TERS", 10_000), cfg_hold_pm=C("HOLD", 300),
                    cfg_stall_pm=C("STALL", 100))
    port, free, done = host.p, IMAGE // (host.rows * host.planes), dict(reads=0, writes=0, admin=0)
    room = host.scratch + 64 * host.planes + 1024                       # behind the scratch memory of the driver

    async def reads():
        while busy:
            await port.read(0, room, 32, step=37 << 12, span=IMAGE << 12)
            for k in (0, 13, 31):
                assert await port.beats(room + 64 * k, 64) == await port.beats(image(37 * k % IMAGE), 64), f"read {k} brings other data"
            for _ in range(3):
                assert await host.admin(0x20, fw.VID, user=fw.MMIO) == [0x42460001]
                smart = await host.admin(0x04, 0, 2)
                assert smart[0] & 1 and smart[0] >> 128 & (1 << 48) - 1 > 0, "smart log: no pages read"
                done["admin"] += 2
            done["reads"] += 32

    async def writes():
        row = 0
        while busy and row < host.rows:
            bad = await host.put(host.page(free, row), image(host.page(1, row)), host.planes)
            assert not bad, f"writes refused: {bad}"
            done["writes"] += host.planes
            row += 1

    busy = True
    jobs = [cocotb.start_soon(reads()), cocotb.start_soon(writes())]
    got = await stream(npu, layers, n)
    busy = False
    for j in jobs:
        await j
    assert min(done.values()) > 0
    return [dict(**got, **done)]


async def greedy(npu):
    """The control processor asks for as many pages as it can. The reader has to get its turn on every port."""
    d, layers, n = npu.d, C("LAYERS", 1), C("EXPERTS", KINDS)
    host = await up(npu)
    job = cocotb.start_soon(host.p.read(0, host.scratch, C("READS", 1500), step=37 << 12, mstep=0, span=IMAGE << 12, most=250))
    await host.p.wait(20)
    got = await stream(npu, layers, n)
    assert not job.done(), "the control processor was ready before the reader: more READS"
    left = 1500 - int(d.r_done.value)
    assert all(st == (0, 0) for st in await job)
    return [dict(**got, cp_pages_left=left)]


async def crowded(npu):
    """0x4: the channel has no room for so many pages at a time. They are sent again until all of them are there."""
    host = await up(npu, open_rows=1)
    await host.limits(128, 128, units=8)
    first, port = IMAGE - host.planes, host.p
    assert not await host.put(first, image(first), host.planes)
    answers = len(port.us["W"])
    got = await stream(npu, C("LAYERS", 1), C("EXPERTS", KINDS))
    assert answers > IMAGE, "no write was refused"
    return [dict(refused=answers - IMAGE, **got)]


async def stages(npu):
    """Pages whose read level has moved, the host repeats the reads: the reader of the experts and the driver both ask again."""
    host = await up(npu, start=dict(retry_host=1), cfg_tprog=C("TPROG", 5000), cfg_ters=C("TERS", 10_000))
    await npu.set(cfg_shift_pm=C("SHIFT", 300))
    job = cocotb.start_soon(host.refresh(0))
    got = await stream(npu, C("LAYERS", 1), C("EXPERTS", KINDS))
    await job
    assert got["retries"] > 0
    await npu.set(cfg_shift_pm=0)
    await npu.again()
    return [dict(**got, afterwards=brief(await stream(npu, C("LAYERS", 1), C("EXPERTS", KINDS))))]


# ---------------------------------------------------------------- price
async def price(npu):
    """The runs of EACH share one start and one load; each has its own stream."""
    d, host, rows, fresh = npu.d, None, [], dict(row=0, page=None)

    async def prepare(case):
        """With short times: what a case needs that is not its price. The first page of a block brings an erase with it."""
        await npu.set(cfg_ters=2000, cfg_tprog=1000)
        if case == "refresh" and fresh["row"] == 0:
            assert not await host.rewrite(0, 0, set(range(host.planes)))
            fresh["row"] = 1
        if case in ("cache", "tables") and fresh["page"] is None:       # in blocks of their own
            fresh["page"] = host.page(-(-IMAGE // (host.rows * host.planes)), 0)
            assert not await host.put(fresh["page"], 0, host.planes)
            fresh["page"] += host.planes
        await host.limits(C("MAXP", 128), C("MAXE", 128))
        await npu.set(cfg_ters=C("TERS", 3_000_000), cfg_tprog=C("TPROG", 75_000))

    async def work(case, span, times, batch, every):
        await host.p.wait(C("AT", 15))
        span["from"] = int(d.now.value)
        if case == "refresh":                                           # `times` rows of pages of the experts
            for _ in range(times):
                assert not await host.rewrite(0, fresh["row"], set(range(host.planes)))
                fresh["row"] += 1
        elif case == "cache":                                           # new pages, behind the ones that are there
            for k in range(times):
                t = int(d.now.value)
                assert not await host.put(fresh["page"], 0, batch)
                fresh["page"] += batch
                rest = every - (int(d.now.value) - t) / 1000
                if k + 1 < times and rest > 0:
                    await host.p.wait(rest)
        elif case == "erase":                                           # first pages of new blocks
            block = -(-IMAGE // (host.rows * host.planes)) + 1
            assert not await host.put(host.page(block, 0), 0, batch)
        elif case == "tables":
            await npu.set(cfg_pfail_pm=1000)                            # whether a program fails is decided when it starts
            job = cocotb.start_soon(host.put(fresh["page"], 0, 1))
            await host.p.wait(8)
            await npu.set(cfg_pfail_pm=0)
            assert list((await job).values()) == [(fw.W_FAIL, 0)], "the program has not failed"
            host.due = 2
            await host.settled(poll_us=1)
        else:
            assert case == "base", f"no such case: {case}"
        span["to"] = int(d.now.value)

    for _ in each():
        case, layers, n, tr, att, stage = C("CASE", "base"), C("LAYERS", 2), C("EXPERTS", 8), C("TR", 2000), C("ATT", 0.0), None if LANES else C("STAGE", 0)
        every, batch, times, rate = C("EVERY", 262.0), C("BATCH", 1), C("N", 1), C("RATE", 0)
        cfg = dict(cfg_tr=tr, cfg_stage=stage or 0, cfg_att=round(att * n * PAGES * 4096 / LINK), cfg_first=round(1000 * C("FIRST", 0.0)))
        if host is None:
            host = await up(npu, **cfg)
        else:
            await npu.again()
            await npu.set(**cfg)
        await prepare(case)
        await npu.again()
        port, span = host.p, {}
        port.us["W"].clear()
        port.us["R"].clear()
        same = dict(tr_ns=tr, layers=layers, experts=n, att=att, stage=stage, first_us=C("FIRST", 0.0))
        row = dict(case=case, **same, tprog_ns=C("TPROG", 75_000), ters_ns=C("TERS", 3_000_000), max_prog=C("MAXP", 128), max_erase=C("MAXE", 128))
        if case != "base":
            row |= dict(times=times) | (dict(batch=batch) if case != "refresh" else {}) | (dict(every_us=every) if case == "cache" else {})
        job = cocotb.start_soon(work(case, span, times, batch, every))
        if rate:                                                        # no experts: reads that jump about in the image
            count = C("READS", 4000)
            await port.read(0, host.scratch, count, step=1009 << 12, mstep=0, span=IMAGE << 12, gap=1000 // rate, most=250)
            assert job.done(), "the work was not over when the reads ended"
            lat = np.sort(port.us["R"])
            q = lambda f: int(lat[min(count - 1, int(f * count))])
            row |= dict(reads_per_us=rate, reads=count, lat_ns=dict(median=q(.5), p99=q(.99), p999=q(.999), longest=int(lat[-1])),
                        slower_than_10us=int((lat > 10_000).sum()))
        else:
            row |= await stream(npu, layers, n)
            row["lost_us"] = round(row["took_us"] - row["ideal_us"], 1)
            for r in rows:                                              # by how much the last result comes later
                if r["case"] == "base" and "finish_us" in r and all(r[k] == v for k, v in same.items()):
                    row["late_us"] = round(row["finish_us"] - r["finish_us"], 1)
            await job
            assert case == "base" or span["to"] < int(d.t_last.value), "the work was not over when the stream ended"
        if case != "base":
            w = np.sort(port.us["W"]) / 1000
            row |= dict(work_us=round((span["to"] - span["from"]) / 1000, 1), programs=len(w),
                        write_us=dict(median=round(float(w[len(w) // 2]), 1), longest=round(float(w[-1]), 1)))
        rows.append(row)
        say(npu, row)
    return rows


FUNCTION = {"first": first, "life": life, "later": later, "mixed": mixed, "greedy": greedy, "crowded": crowded, "stages": stages}
