"""Tests of the shell (tb_shell.sv). Run them with run.py. N = copies of `copies`, STEP = every how many cycles `stop_everywhere` stops (1 = each)."""
import os
import random
import zlib

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, with_timeout
from cocotb.utils import get_sim_time

ID, CMD, STOP, STATUS, ERROR, MODE, SRC, DST, LEN, SEED, LIMIT = 0x00, 0x08, 0x0C, 0x10, 0x14, 0x18, 0x1C, 0x20, 0x24, 0x28, 0x2C
CRC_RD, CRC_WR, BAD, BAD_AT = 0x30, 0x34, 0x38, 0x3C
COUNTERS = {0x40: "c_ar", 0x44: "c_r", 0x48: "c_aw", 0x4C: "c_w", 0x50: "c_busy"}       # of the last run; what the bench counts itself
TABLE = 0x400
COPY, FILL, CHECK, CRC = range(4)
BUSY, QUIET, DONE, STOPPED, MISMATCH = 1, 2, 4, 8, 16
RD_RESP, WR_RESP, RD_TIME, WR_TIME, RD_MAP, WR_MAP, RD_PROTO, WR_PROTO, REFUSED, ARG, LATE, TAB = (1 << i for i in range(12))
M32 = 0xFFFFFFFF


def pattern(seed, n):
    out = bytearray()
    for i in range((n + 3) // 4):
        x = (seed ^ i) & M32
        x ^= x << 13 & M32
        x ^= x >> 17
        x ^= x << 5 & M32
        out += x.to_bytes(4, "little")
    return bytes(out[:n])


class Bench:
    def __init__(self, dut):
        self.d = dut
        self.clog = int(dut.CHUNK_LG.value)
        self.slots = int(dut.SLOTS.value)
        self.cb = 1 << self.clog

    async def begin(self, seed=1, profile="none"):
        d = self.d
        cocotb.start_soon(Clock(d.clk, 20, "ns").start())
        for i in range(256): d.tab[i].value = -1
        for i in range(self.slots): d.sl_base[i].value = (1 << 27 if self.clog == 13 else 1 << 19) - 1 - i
        self.profile(profile)
        d.seed.value = seed
        d.viol.value = 0
        for k in ("err_r", "err_b", "hold_r", "hold_b", "last_r", "extra_b"): getattr(d, k).value = -1
        d.rst_n.value = 1
        await ClockCycles(d.clk, 3)
        d.rst_n.value = 0                   # a real falling edge
        await ClockCycles(d.clk, 5)
        d.rst_n.value = 1
        d.fl.value = not d.fl.value
        await ClockCycles(d.clk, 3)

    def profile(self, name, rng=random):
        p = dict(ar=0, r=0, aw=0, w=0, b=0, reg=0, lat=0, aww=0)
        if name == "light":   p.update({k: 40 for k in ("ar", "r", "aw", "w", "b")}, lat=4)
        elif name == "board": p.update(ar=20, r=10, aw=20, w=10, b=20, lat=18)
        elif name == "heavy": p.update({k: 200 for k in ("ar", "r", "aw", "w", "b")}, lat=3)
        elif name == "aww":   p.update(ar=90, w=90, aww=1)
        elif name == "random":
            p.update({k: rng.choice((0, 0, 20, 128, 220)) for k in ("ar", "r", "aw", "w", "b")}, lat=rng.choice((0, 1, 5, 30, 70)), aww=rng.randrange(2), reg=rng.choice((0, 128)))
        d = self.d
        d.p_ar.value, d.p_r.value, d.p_aw.value, d.p_w.value, d.p_b.value = p["ar"], p["r"], p["aw"], p["w"], p["b"]
        d.p_reg.value, d.lat.value, d.aw_waits.value = p["reg"], p["lat"], p["aww"]

    async def _reg(self, wr, a, v, strb, sel):
        d = self.d
        d.rq_wr.value, d.rq_a.value, d.rq_d.value, d.rq_s.value, d.rq_sel.value = wr, a, v, strb, sel
        want = not int(d.rq.value)
        d.rq.value = want
        for _ in range(3000):
            await RisingEdge(d.clk)
            if d.ack.value == want: return int(d.ack_d.value) if not wr else None
        raise AssertionError(f"register {a:#x} does not answer")

    async def wr(self, a, v, strb=15, sel=0): await self._reg(1, a, v, strb, sel)
    async def rd(self, a, sel=0): return await self._reg(0, a, 0, 0, sel)

    async def table(self, entries, rng):
        """entries: list of (entry, slot); every slot gets a new physical chunk."""
        d, w = self.d, 40 - self.clog
        lim = 1 << (w - 4)                              # below 64 GiB, as on the board: 0 .. 2 GiB and 32 .. 34 GiB
        bases = set()
        while len(bases) < self.slots:
            b = rng.randrange(1 << (31 - self.clog))
            bases.add(b + (lim >> 1) if rng.random() < .5 else b)
        bases = list(bases)
        rng.shuffle(bases)
        if rng.random() < .5: bases[:2] = [bases[0] | 1, (bases[0] | 1) - 1] if len({bases[0] | 1, (bases[0] | 1) - 1} | set(bases[2:])) == self.slots else bases[:2]
        await self.wr(CMD, 4)
        for i in range(256): d.tab[i].value = -1
        for i, b in enumerate(bases): d.sl_base[i].value = b
        for e, s in entries:
            d.tab[e].value = s
            await self.wr(TABLE + 4 * e, 1 << 31 | bases[s])
        self.bases = bases

    async def setup(self, mode, src, dst, n, seed=0):
        for a, v in ((MODE, mode), (SRC, src), (DST, dst), (LEN, n), (SEED, seed)): await self.wr(a, v)

    async def start(self): await self.wr(CMD, 1)

    async def ended(self, limit=2_000_000):
        if int(self.d.busy.value): await with_timeout(FallingEdge(self.d.busy), limit * 20, "ns")
        await ClockCycles(self.d.clk, 2)

    async def compare(self, mode, src, dst, n, seed=0, part=0):
        d = self.d
        d.ck_mode.value, d.ck_src.value, d.ck_dst.value, d.ck_len.value, d.ck_seed.value, d.ck_part.value = mode, src, dst, n, seed, part
        want = not int(d.ck.value)
        d.ck.value = want
        while d.ck_ack.value != want: await RisingEdge(d.clk)
        await RisingEdge(d.clk)
        assert int(d.diffs.value) == 0, f"{int(d.diffs.value)} beats of the memory differ: mode {mode} {src:#x} -> {dst:#x}, {n} bytes"
        return int(d.ck_crc.value)

    def rules(self):
        assert int(self.d.viol.value) == 0, f"{int(self.d.viol.value)} violations, the first is code {int(self.d.viol_first.value)}"

    async def run(self, mode, src, dst, n, seed=0):
        """One run to its end, everything compared."""
        d = self.d
        before, counts = int(d.wbytes.value), {a: int(getattr(d, c).value) for a, c in COUNTERS.items()}
        await self.setup(mode, src, dst, n, seed)
        await self.start()
        await self.ended()
        st, er = await self.rd(STATUS), await self.rd(ERROR)
        assert er == 0 and st & ~MISMATCH == QUIET | DONE, f"status {st:#x} error {er:#x}"
        for a, c in COUNTERS.items():
            assert await self.rd(a) == int(getattr(d, c).value) - counts[a], f"counter {a:#x} ({c})"
        crc = await self.compare(mode if mode != CRC else CHECK, src, dst, n, seed)
        if mode != FILL: assert await self.rd(CRC_RD) == crc, "CRC of the bytes read"
        if mode in (COPY, FILL):
            assert await self.rd(CRC_WR) == crc, "CRC of the bytes written"
            assert int(d.wbytes.value) - before == n, f"{int(d.wbytes.value) - before} bytes written instead of {n}"
        else: assert int(d.wbytes.value) == before
        if mode == CHECK:
            assert await self.rd(BAD) == int(d.ck_bad.value), "number of wrong bytes"
            assert await self.rd(BAD_AT) == int(d.ck_first.value) & M32, "place of the first wrong byte"
            assert bool(st & MISMATCH) == (int(d.ck_bad.value) > 0)
        self.rules()
        return crc


def two_regions(b, rng):
    """Half of the slots for the source, half for the destination, in random order at two random places of the table."""
    h = b.slots // 2
    s = list(range(b.slots))
    rng.shuffle(s)
    e0, e1 = rng.sample(range(0, 256 // h), 2)
    return [(e0 * h + i, s[i]) for i in range(h)] + [(e1 * h + i, s[h + i]) for i in range(h)], e0 * h * b.cb, e1 * h * b.cb, h * b.cb


@cocotb.test()
async def registers(dut):
    b = Bench(dut)
    await b.begin()
    dut.p_reg.value = 100
    rng = random.Random(5)
    assert await b.rd(ID) == 0x58533031
    assert await b.rd(4) == 40 << 24 | b.clog << 16 | 8 << 8 | 1
    assert await b.rd(STATUS) == QUIET and await b.rd(ERROR) == 0 and await b.rd(LIMIT) == 1 << 20
    have = {a: 0 for a in (SRC, DST, LEN, SEED)} | {LIMIT: 1 << 20}
    for _ in range(60):
        a, v, s = rng.choice(list(have)), rng.getrandbits(32), rng.randrange(16)
        await b.wr(a, v, s)
        m = sum(255 << 8 * i for i in range(4) if s >> i & 1)
        have[a] = have[a] & ~m | v & m
        x = rng.choice(list(have))
        assert await b.rd(x) == have[x], f"register {x:#x}"
    for a in (0x60, 0x3FC, 0x800, 0x1400, 0xFFFC):
        await b.wr(a, M32)
        assert await b.rd(a) == 0
    w = 40 - b.clog
    tab = {}
    for _ in range(300):
        e, v = rng.randrange(256), rng.getrandbits(w) | rng.choice((0, 1, 1)) << 31
        await b.wr(TABLE + 4 * e, v)
        tab[e] = v
    for e in range(256):
        v = await b.rd(TABLE + 4 * e)
        assert v == tab[e] if e in tab else not v >> 31, f"entry {e}"
    await b.wr(TABLE, 1 << 31, strb=7)                       # half a write is no entry
    assert await b.rd(ERROR) == TAB
    await b.wr(CMD, 4)
    assert not any([await b.rd(TABLE + 4 * e) >> 31 for e in range(0, 256, 5)])
    await b.wr(CMD, 2)
    assert await b.rd(ERROR) == 0
    t0 = await b.rd(0x54)
    await ClockCycles(dut.clk, 1000)
    assert 1000 <= (await b.rd(0x54)) - t0 < 1030
    b.rules()


@cocotb.test()
async def copies(dut):
    """Random copies, all lengths and alignments, chunks in random order; with them some fills, checks and CRC runs."""
    n_all, rng, b = int(os.environ.get("N", 500)), random.Random(int(os.environ.get("SEED", 1))), Bench(dut)
    big = b.clog == 21
    await b.begin(seed=rng.getrandbits(31))
    seen, done, most, chunk_pairs = set(), 0, 0, 0
    while done < n_all:
        if done % (3 if big else 40) == 0:
            ent, s0, d0, size = two_regions(b, rng)
            await b.table(ent, rng)
        b.profile("board" if big else "random" if done % 5 else "none", rng)
        kind = rng.random()
        if kind < .3:    n = rng.randint(1, 64)
        elif kind < .6:  n = rng.randint(1, 700)
        elif kind < .84: n = rng.randint(1, 8192)
        elif kind < .95: n = max(1, rng.choice((16, 256, 512, 1024, 4096, 8192, 12288)) + rng.randint(-17, 17))
        else:            n = rng.randint(b.cb, 3 * b.cb + b.cb // 2)
        if big: n = rng.choice((n % 50000 + 1, rng.randint(1, 300), b.cb + rng.randint(-20, 20), 2 * b.cb + rng.randint(1, 99)))
        src, dst = rng.randint(0, size - n), rng.randint(0, size - n)
        if rng.random() < .3 and n < b.cb:                  # right at a border of two chunks
            src = min(size - n, max(0, rng.randint(1, size // b.cb - 1) * b.cb - rng.randint(0, n)))
        if rng.random() < .3 and n < b.cb:
            dst = min(size - n, max(0, rng.randint(1, size // b.cb - 1) * b.cb - rng.randint(0, n)))
        if done < 256: src, dst = (src & ~15) + done % 16, (dst & ~15) + done // 16
        if src + n > size: src -= 16
        if dst + n > size: dst -= 16
        await b.run(COPY, s0 + src, d0 + dst, n)
        seen.add((src % 16, dst % 16))
        most = max(most, (s0 + src + n - 1 >> b.clog) - (s0 + src >> b.clog) + 1)
        chunk_pairs += (s0 + src + n - 1 >> b.clog) != (s0 + src >> b.clog)
        done += 1
        if done % 25 == 0:
            sd, m = rng.getrandbits(32), rng.randint(1, 3000)
            await b.run(FILL, 0, d0 + 33 * (done % 7), m, sd)
            await b.run(CHECK, d0 + 33 * (done % 7), 0, m, sd)
            await b.run(CRC, s0 + 5, 0, m)
    if n_all >= 256: assert len(seen) == 256
    dut._log.info(f"RESULT copies={done} alignments={len(seen)} most_chunks={most} over_a_chunk_border={chunk_pairs} read_bursts={int(dut.c_ar.value)} "
                  f"read_beats={int(dut.c_r.value)} write_bursts={int(dut.c_aw.value)} write_beats={int(dut.c_w.value)} "
                  f"bursts_above_2GiB={int(dut.high.value)} bursts_to_a_4KiB_border={int(dut.to4k.value)}")
    assert int(dut.high.value) > 0 and chunk_pairs > 0 and int(dut.to4k.value) > 0


@cocotb.test()
async def crc_and_pattern(dut):
    """Numbers from outside the bench: zlib and the pattern in Python."""
    b, rng = Bench(dut), random.Random(3)
    await b.begin()
    ent, s0, d0, size = two_regions(b, rng)
    await b.table(ent, rng)
    for n in [*range(1, 40), 255, 256, 257, 4096, 9001]:
        sd = rng.getrandbits(32)
        at = s0 + rng.randrange(200)
        crc = await b.run(FILL, 0, at, n, sd)
        assert crc == zlib.crc32(pattern(sd, n)), f"{n} bytes"
        await b.run(CHECK, at, 0, n, sd)
        assert await b.rd(BAD) == 0
        for p in sorted({0, n - 1, rng.randrange(n)}):       # one wrong bit is found, at its place
            dut.fb_at.value = at + p
            dut.fb.value = not int(dut.fb.value)
            await ClockCycles(dut.clk, 2)
        await b.run(CHECK, at, 0, n, sd)
        assert await b.rd(BAD) == len({0, n - 1, p}) or n > 2
        assert await b.rd(BAD) >= 1 and await b.rd(BAD_AT) == 0


@cocotb.test()
async def stop_everywhere(dut):
    """A stop at every cycle of a small run: it ends, nothing is under way, no half burst, nothing outside the destination; then a full run works."""
    b, rng, step = Bench(dut), random.Random(7), int(os.environ.get("STEP", 7))
    await b.begin()
    ent, s0, d0, size = two_regions(b, rng)
    await b.table(ent, rng)
    stops = cut = finished = 0
    worst = 0
    for prof in ("none", "light", "aww", "board") + (("heavy",) if step == 1 else ()):
        for mode in (COPY, FILL, CRC):
            b.profile(prof)
            src, dst, n = s0 + b.cb - 300, d0 + b.cb - 700, 1005
            await b.setup(mode, src, dst, n, 99)
            at = 0
            while True:
                await b.start()
                await ClockCycles(dut.clk, at) if at else None
                await b.wr(STOP, 1)
                for k in range(4000):
                    st = await b.rd(STATUS)
                    if st & (BUSY | QUIET) == QUIET: break
                else: raise AssertionError(f"not quiet: {prof} mode {mode} stop after {at} cycles, status {st:#x}")
                worst = max(worst, k)
                assert st in (QUIET | DONE, QUIET | STOPPED), f"status {st:#x}"
                assert await b.rd(ERROR) == 0
                count = [int(getattr(dut, c).value) for c in ("c_ar", "c_r", "c_aw", "c_w", "c_b")]
                await ClockCycles(dut.clk, 40)
                assert count == [int(getattr(dut, c).value) for c in ("c_ar", "c_r", "c_aw", "c_w", "c_b")], "traffic after quiet"
                if mode != CRC:
                    await b.compare(mode, src, dst, n, 99, part=1)
                    if st & DONE: assert int(dut.moved.value) == n
                b.rules()
                await b.start()                             # refused while the stop stands
                assert await b.rd(ERROR) == REFUSED
                await b.wr(CMD, 2)
                await b.wr(STOP, 0)
                stops += 1
                cut += st == QUIET | STOPPED
                # the next whole run is right, from other data
                await b.run(mode, src, dst, n, 99 + stops)
                if mode == FILL: await b.wr(SEED, 99)
                if st & DONE:
                    finished += 1
                    break
                at += step
    dut._log.info(f"RESULT stops={stops} cut_off={cut} after_the_end={finished} most_status_reads_until_quiet={worst + 1}")
    assert cut > stops / 2


@cocotb.test()
async def errors(dut):
    """An error answer at every beat, an answer that never comes, a wrong RLAST, a confirmation too many: a sticky bit, never a hang."""
    b, rng, step = Bench(dut), random.Random(9), int(os.environ.get("STEP", 7))
    await b.begin()
    ent, s0, d0, size = two_regions(b, rng)
    await b.table(ent, rng)
    await b.wr(LIMIT, 150)
    n_cases = 0
    for prof in ("none", "light"):
        b.profile(prof)
        src, dst, n = s0 + 5, d0 + 250, 1500
        beats, rb, wb = (src % 16 + n + 15) // 16, 6, 7
        for knob, counter, at, bit, held in ([("err_r", "c_r", k, RD_RESP, 0) for k in range(0, beats, step)] + [("err_b", "c_b", k, WR_RESP, 0) for k in range(wb)] +
                                             [("last_r", "c_r", k, RD_PROTO, 0) for k in range(0, beats, step)] +
                                             [("hold_r", "c_ar", k, RD_TIME, 1) for k in range(rb)] + [("hold_b", "c_aw", k, WR_TIME, 1) for k in range(wb)]):
            getattr(dut, knob).value = int(getattr(dut, counter).value) + at
            await b.setup(COPY, src, dst, n)
            await b.start()
            await b.ended(20000)
            what = f"{prof} {knob} {at}"
            for _ in range(300):
                st = await b.rd(STATUS)
                if held or st & QUIET: break
            er = await b.rd(ERROR)
            assert er & bit and not er & ~(bit | (RD_TIME | WR_TIME if held else 0)), f"{what}: error {er:#x}"
            assert not st & (DONE | STOPPED | BUSY), f"{what}: status {st:#x}"
            if held:
                assert not st & QUIET, f"{what}: says quiet while an answer is owed"
                await b.start()
                await b.wr(CMD, 2)                          # neither a start nor clearing is possible now
                await b.wr(CMD, 4)
                er = await b.rd(ERROR)
                assert er & bit and er & REFUSED, f"{what}: {er:#x}"
                dut.let_go.value = 1
                for _ in range(300):
                    if await b.rd(STATUS) & QUIET: break
                else: raise AssertionError(f"{what}: never quiet")
                dut.let_go.value = 0
            getattr(dut, knob).value = -1
            await b.start()                                 # a sticky bit holds the next start back
            assert await b.rd(ERROR) & REFUSED
            await b.compare(COPY, src, dst, n, part=1)
            b.rules()
            await b.wr(CMD, 2)
            assert await b.rd(ERROR) == 0
            await b.run(COPY, src, dst, n)
            n_cases += 1
    # one confirmation too many: after the last one, when nobody waits any more
    dut.extra_b.value = int(dut.c_b.value) + 7
    await b.setup(COPY, src, dst, n)
    await b.start()
    await b.ended(20000)
    await ClockCycles(dut.clk, 50)
    assert await b.rd(ERROR) == WR_PROTO
    dut._log.info(f"RESULT error_cases={n_cases + 1}")


@cocotb.test()
async def stopped_and_error(dut):
    """A stop, and only then an error answer to a burst that was under way: `stopped` and the bit of ERROR stand together, and the next start waits for a clear."""
    b, rng = Bench(dut), random.Random(21)
    await b.begin()
    ent, s0, d0, size = two_regions(b, rng)
    await b.table(ent, rng)
    for knob, counter, started, bit in (("err_b", "c_b", "c_aw", WR_RESP), ("err_r", "c_r", "c_ar", RD_RESP)):
        dut.lat.value = 150
        first = int(getattr(dut, started).value)
        getattr(dut, knob).value = int(getattr(dut, counter).value) + 1
        await b.setup(COPY, s0 + 3, d0 + 9, 3000)
        await b.start()
        for _ in range(1000):
            if int(getattr(dut, started).value) >= first + 2: break
            await RisingEdge(dut.clk)
        await b.wr(STOP, 1)
        await ClockCycles(dut.clk, 5)
        st = await b.rd(STATUS)
        assert st == STOPPED and await b.rd(ERROR) == 0, f"{knob}: the error came too early for this test, status {st:#x}"
        for _ in range(300):
            if (st := await b.rd(STATUS)) & QUIET: break
        er = await b.rd(ERROR)
        assert st == QUIET | STOPPED and er == bit, f"{knob}: status {st:#x} error {er:#x}"
        await b.wr(STOP, 0)
        await b.start()
        assert await b.rd(ERROR) == bit | REFUSED
        getattr(dut, knob).value = -1
        await b.wr(CMD, 2)
        await b.compare(COPY, s0 + 3, d0 + 9, 3000, part=1)
        await b.run(COPY, s0 + 3, d0 + 9, 3000)


@cocotb.test()
async def refused(dut):
    """What is not in the table is not touched."""
    b, rng = Bench(dut), random.Random(11)
    await b.begin(profile="light")
    ent, s0, d0, size = two_regions(b, rng)
    await b.table(ent, rng)
    free = next(e for e in range(256) if e not in dict(ent) and e + 1 not in dict(ent) and e + 1 < 256)
    top = 1 << (b.clog + 8)
    cases = [(COPY, free * b.cb, d0, 64, RD_MAP), (COPY, s0, free * b.cb + 100, 64, WR_MAP), (COPY, s0 + size - 500, d0, 1000, RD_MAP),
             (COPY, s0, d0 + size - 500, 1000, WR_MAP), (FILL, 0, d0 + size - 1, 2, WR_MAP), (CHECK, s0 + size - 16, 0, 17, RD_MAP),
             (COPY, top + s0, d0, 64, RD_MAP), (COPY, s0, 2 * top + d0, 64, WR_MAP), (COPY, 0xFFFFFFF0, d0, 64, RD_MAP), (COPY, s0, d0, 0, ARG)]
    if s0 + size in [e * b.cb for e, _ in ent] or d0 + size in [e * b.cb for e, _ in ent]:          # the two regions touch: use the other end
        cases = [c for c in cases if c[3] in (64, 0)]
    for mode, s, d, n, bit in cases:
        await b.setup(mode, s, d, n, 1)
        await b.start()
        await b.ended(20000)
        for _ in range(300):
            if (st := await b.rd(STATUS)) & QUIET: break
        er = await b.rd(ERROR)
        assert er == bit and st & ~MISMATCH == QUIET, f"{mode} {s:#x} {d:#x} {n}: status {st:#x} error {er:#x}"
        await b.wr(CMD, 2)
        # bytes before the border may be there; compare only what lies inside
        inside = min(n, size - (d - d0) if d0 <= d < d0 + size else 0, size - (s - s0) if mode == COPY and s0 <= s < s0 + size else 0 if mode == COPY else n)
        if mode != CHECK and inside: await b.compare(mode, s, d, inside, 1, part=1)
        else: await b.compare(3, 0, 0, 0)
        b.rules()                                           # code 15 would be an address that is no chunk of ours
    # writes to the table and a second start during a run
    await b.setup(COPY, s0, d0, 20000)
    await b.start()
    await b.wr(TABLE + 4 * ent[0][0], 0)
    await b.start()
    await b.wr(CMD, 4)
    await b.ended()
    assert await b.rd(ERROR) == TAB | REFUSED
    assert await b.rd(STATUS) == QUIET | DONE
    await b.compare(COPY, s0, d0, 20000)
    b.rules()


@cocotb.test()
async def late_register(dut):
    """xs_axil alone: a register that answers late ends in a mark, not in a hang, and its late answer is given to nobody."""
    b, rng = Bench(dut), random.Random(13)
    await b.begin()
    have, late = [0] * 16, 0
    for i in range(16): await b.wr(4 * i, 0, sel=1)
    for k in range(200):
        slow = rng.choice((0, 0, 1, 7, 29, 31, 32, 60))
        dut.slow.value = slow
        dut.p_reg.value = rng.choice((0, 128))
        i, v, was = rng.randrange(16), rng.getrandbits(32), int(dut.n_late.value)
        if rng.random() < .5:
            await b.wr(4 * i, v, sel=1)
            have[i] = v
            got = have[i]
        else: got = await b.rd(4 * i, sel=1)
        await ClockCycles(dut.clk, 2)
        is_late = int(dut.n_late.value) - was
        assert is_late == (slow > 31), f"{slow} cycles"
        assert got == (0xDEADBEEF if is_late else have[i]) or got == have[i] == v, f"access {k}: {got:#x}"
        late += is_late
        if is_late: await ClockCycles(dut.clk, 70)              # until the register has answered: before that, a further access would be lost (dead_register)
    b.rules()
    dut._log.info(f"RESULT late={late} of 200")
    assert late > 20


@cocotb.test()
async def dead_register(dut):
    """xs_axil alone: behind a register that never answers, every further access ends at once; when the register answers after all, all is well again."""
    b = Bench(dut)
    await b.begin()
    for i in range(16): await b.wr(4 * i, 100 + i, sel=1)

    async def timed(what):
        t, n = get_sim_time("ns"), int(dut.n_late.value)
        got = await what
        cycles = (get_sim_time("ns") - t) / 20
        await ClockCycles(dut.clk, 2)
        return got, cycles, int(dut.n_late.value) - n
    for first_is_read in (1, 0):
        dut.slow.value = 1 << 30
        got, cycles, late = await timed(b.rd(4, sel=1) if first_is_read else b.wr(4, 777, sel=1))
        assert late == 1 and cycles > 32 and got in (0xDEADBEEF, None), f"{got} after {cycles} cycles, late {late}"
        for k in range(20):
            got, cycles, late = await timed(b.rd(4 * (k % 16), sel=1) if k % 3 else b.wr(4 * (k % 16), 999, sel=1))
            assert cycles < 12 and late == 1 and got == (0xDEADBEEF if k % 3 else None), f"access {k} behind the dead register: {got} after {cycles} cycles, late {late}"
        dut.slow.value = 0
        await ClockCycles(dut.clk, 5)
        for i in range(16):                                     # the writes behind the dead register were lost, the one that it held has come through
            got, _, late = await timed(b.rd(4 * i, sel=1))
            assert late == 0 and got == (777 if i == 1 and not first_is_read else 100 + i), f"register {i}: {got}"
    b.rules()
