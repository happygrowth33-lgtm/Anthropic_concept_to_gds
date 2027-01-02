"""Functional tests of hbm_ctrl with PHY and device models.

The ports are driven from here, cycle by cycle, against a reference in plain Python: a list of
all values that each word ever had. Requests are placed at the falling clock edge; all ready
signals are registers, so what counts at the next rising edge is known at that moment.
"""
import random
from pathlib import Path

import cocotb
import numpy as np
from cocotb.triggers import FallingEdge

import hbm4_cfg
import trace_check as tc
from bench import CAPACITY, CK_PER_CYCLE, N_PC, PRESET, RATE, clean, cycles, drain, drive, limits, rates, snap, start

M32 = 0xFFFFFFFF
T = hbm4_cfg.device(RATE, PRESET)


def place(a):
    """Address map as documented: 64 words per row of a bank pair, even and odd words in the two
    bank groups, then stack IDs, banks, rows."""
    chunk, off = divmod(a, 64)
    q, sid = divmod(chunk, 3)
    row, ba = divmod(q, 8)
    return dict(sid=sid, bg=off % 2, ba=ba, row=row, col=off // 2)


def first_contents(a):
    """What the device model shows for a word that nobody wrote, from hbm4_pkg::init_cell."""
    p = place(a)
    key = p["sid"] << 23 | p["bg"] << 22 | p["ba"] << 19 | p["row"] << 5 | p["col"]
    word = 0
    for pc in range(N_PC):
        x = (key * 0x9E3779B1 & M32) ^ (pc * 0x85EBCA6B & M32)
        x = (x ^ x >> 15) * 0x2545F491 & M32
        for i in range(8):
            word |= (((x ^ x >> 13) + i * 0x6C078965) & M32) << 32 * (8 * pc + i)
    return word


class Client:
    """Drives the three request ports and checks both data ports."""

    def __init__(self, dut, seed=1):
        self.dut, self.rng = dut, random.Random(seed)
        self.hist = {}                          # word -> values, oldest first
        self.wq, self.rq, self.kq = [], [], []  # requests still to be placed
        self.want_r, self.want_k = [], {}
        self.gap = (0.0, 0.0, 0.0)              # chance of an idle cycle on each port
        self.now = 0
        self.accepted = {"w": 0, "r": 0, "k": 0}
        self.lat_r, self.blocks = [], []
        self.last_tag = None
        self.behind = 0                         # requests of port K taken while a write to their block waited at the port

    def values(self, a):
        return self.hist.setdefault(a, [first_contents(a)])

    def data(self):
        return self.rng.getrandbits(256 * N_PC)

    def write(self, a, d=None):
        self.wq.append((a, self.data() if d is None else d))

    def read(self, a):
        self.rq.append(a)

    def block(self, b, mask=0xFFFF):
        self.kq.append((b, mask))

    async def cycle(self):
        d = self.dut
        await FallingEdge(d.clk)
        self.now += 1
        # data that left the design at the last rising edge
        if int(d.hd_valid.value):
            assert self.want_r, "port R: data that nobody asked for"
            a, good, t = self.want_r.pop(0)
            assert int(d.hd_data.value) == good, f"port R: word {a} is wrong"
            self.lat_r.append(self.now - t)
        if int(d.kd_valid.value):
            tag = int(d.kd_tag.value)
            assert tag in self.want_k, f"port K: tag {tag} was not asked for"
            b, seen, left, t = self.want_k[tag]             # left: the wanted words that have not come yet, lowest first
            assert self.last_tag in (None, tag), "port K: two requests are mixed"
            n = left[0]
            a = 16 * b + n
            assert int(d.kd_word.value) == n, f"port K: word {int(d.kd_word.value)} of block {b} instead of {n}"
            assert int(d.kd_data.value) in self.values(a)[seen[n]:], f"port K: word {a} is wrong or too old"
            assert int(d.kd_last.value) == (len(left) == 1), "port K: end of request"
            self.last_tag = tag if left[1:] else None
            if left[1:]:
                self.want_k[tag] = (b, seen, left[1:], t)
            else:
                del self.want_k[tag]
                self.blocks.append((b, self.now - t))
        # requests for the next rising edge; a write counts before a read of the same cycle
        w = bool(self.wq) and (self.held[0] or self.rng.random() >= self.gap[0])
        r = bool(self.rq) and (self.held[1] or self.rng.random() >= self.gap[1])
        k = bool(self.kq) and len(self.want_k) < 32 and (self.held[2] or self.rng.random() >= self.gap[2])
        d.x_hw_valid.value, d.x_hr_valid.value, d.x_kr_valid.value = int(w), int(r), int(k)
        if w:
            a, v = self.wq[0]
            d.x_hw_addr.value, d.x_hw_data.value = a, v
            if int(d.hw_ready.value):
                self.values(a).append(v)
                self.wq.pop(0)
                self.accepted["w"] += 1
        waits = self.wq[0][0] if w and not int(d.hw_ready.value) else None      # a write that is offered and not taken
        if r:
            a = self.rq[0]
            d.x_hr_addr.value = a
            if int(d.hr_ready.value):
                assert a != waits, f"port R: a read passes the write to its word {a}, which waits at the port"
                self.want_r.append((a, self.values(a)[-1], self.now))
                self.rq.pop(0)
                self.accepted["r"] += 1
        if k:
            b, mask = self.kq[0]
            if not self.held[2]:
                self.tag = self.rng.choice([t for t in range(32) if t not in self.want_k])
            d.x_kr_addr.value, d.x_kr_tag.value, d.x_kr_mask.value = b, self.tag, mask
            if int(d.kr_ready.value):
                seen = [len(self.values(16 * b + i)) - 1 for i in range(16)]
                if waits is not None and b == waits // 16:      # taken before the write that waits at the port: the data are that write's or newer
                    seen[waits % 16] += 1
                    self.behind += 1
                self.want_k[self.tag] = (b, seen, [i for i in range(16) if mask >> i & 1], self.now)
                self.kq.pop(0)
                self.accepted["k"] += 1
                k = False
        # a request that was not taken stays as it is
        self.held = (w and not int(d.hw_ready.value), r and not int(d.hr_ready.value), k)

    held = (False, False, False)
    tag = 0

    def busy(self):
        return bool(self.wq or self.rq or self.kq or self.want_r or self.want_k)

    async def finish(self, limit=20000):
        t = self.now
        while self.busy():
            assert self.now - t < limit, f"no end in sight: {len(self.wq)} writes, {len(self.rq)}+{len(self.want_r)} reads, {len(self.kq)}+{len(self.want_k)} blocks"
            await self.cycle()
        await self.cycle()                      # takes the last request away

    async def step(self, n):
        for _ in range(n):
            await self.cycle()


async def client(dut, seed=1, **knobs):
    await start(dut, **knobs)
    drive(dut, ext=1)
    return Client(dut, seed)


def spread(rng, n):
    """Addresses at the edges of every field of the map and at random."""
    edges = [0, 1, 2, 15, 16, 63, 64, 65, 127, 128, 192, 64 * 23, 64 * 24, 64 * 24 * 12287, CAPACITY - 1, CAPACITY - 2, CAPACITY - 64, CAPACITY // 2]
    edges += [1 << i for i in range(25) if 1 << i < CAPACITY]
    return edges + [rng.randrange(CAPACITY) for _ in range(n)]


@cocotb.test()
async def settings_are_current(dut):
    """hbm4_cfg_pkg.sv is what hbm4_cfg.py makes of the parameter table today."""
    await start(dut)
    assert (Path(hbm4_cfg.HERE) / "hbm4_cfg_pkg.sv").read_text() == hbm4_cfg.package()


@cocotb.test()
async def address_map(dut):
    """Untouched cells show their place in the stack, on both read ports."""
    c = await client(dut)
    todo = spread(c.rng, 60)
    for a in todo:
        c.read(a)
    for a in todo:
        c.block(a // 16)
    await c.finish()
    clean(snap(dut), "address map")


@cocotb.test()
async def map_is_one_to_one(dut):
    """Writes to words that differ in one address bit must not meet in one cell."""
    c = await client(dut, 2)
    base = 64 * 24 * 5 + 37
    near = [base] + [base ^ 1 << i for i in range(25) if base ^ 1 << i < CAPACITY] + [base + 64 * i for i in range(1, 49)]
    for a in near:
        c.write(a)
    await c.finish()
    for a in near:
        c.read(a)
    await c.finish()
    clean(snap(dut), "one to one")


@cocotb.test()
async def odd_pieces(dut):
    """Runs that start and end anywhere, single words, half pairs, ends of rows."""
    c = await client(dut, 3)
    runs = [(0, 1), (3, 1), (5, 2), (62, 5), (127, 1), (128, 64), (1000, 131), (64 * 100 + 63, 66), (CAPACITY - 3, 3)]
    for a, n in runs:
        for i in range(n):
            c.write(a + i)
    for a, n in runs:
        for i in range(n):
            c.read(a + i)
    await c.finish()
    for a, n in runs:                           # the words around them are untouched
        c.read(max(a - 1, 0))
        c.read(min(a + n, CAPACITY - 1))
        c.block(a // 16)
    await c.finish()
    clean(snap(dut), "odd pieces")


@cocotb.test()
async def newest_value(dut):
    """Write and read of one word in the same cycle, one apart, and overwritten several times."""
    c = await client(dut, 4)
    for lead in range(-3, 4):                   # the read comes `lead` cycles after the write
        for a in (64 * 300 + 7, 64 * 300 + 8, 64 * 324 + 7):
            for _ in range(3):
                while c.busy():
                    await c.cycle()
                await c.step(c.rng.randrange(1, 60))
                if lead < 0:
                    c.read(a)
                    await c.step(-lead)
                    c.write(a)
                else:
                    c.write(a)
                    if lead:
                        await c.step(lead)
                    c.read(a)
                    c.block(a // 16)
    for i in range(40):                         # the same word again and again
        c.write(64 * 77 + 5)
        c.read(64 * 77 + 5)
        c.block(4 * 77)
    await c.finish()
    clean(snap(dut), "newest value")


@cocotb.test()
async def read_behind_a_waiting_write(dut):
    """A write and a read of its word are offered together while the write port is closed: the read sees the write."""
    c = await client(dut, 12)
    closed = 0
    for i in range(400):                        # single words in many rows close the write port again and again
        a = 64 * c.rng.randrange(CAPACITY // 64) + c.rng.randrange(64)
        c.write(a)
        c.read(a) if i % 3 else c.block(a // 16)
        while c.wq or c.rq or c.kq:
            await c.cycle()
            closed += c.held[0]
    await c.finish()
    assert closed > 1000, "the write port was hardly ever closed"
    clean(snap(dut), "read behind a waiting write")


@cocotb.test()
async def random_mix(dut):
    """Short runs and blocks in few rows, some of them in one bank pair, with pauses on every port."""
    for seed in range(6):
        c = await client(dut, 10 + seed, idle=[32, 1, 4, 200, 32, 2][seed], k_share=[0, 128, 0, 32, 255, 64][seed], w_hi=[64, 1, 100, 8, 64, 30][seed],
                         w_len=[128, 1, 4, 64, 255, 16][seed], r_len=[0, 1, 200, 16, 32, 4][seed], r_burst=[16, 1, 4, 31, 8, 2][seed])
        chunks = [0, 1, 24, 48, 25] if seed % 2 else [c.rng.randrange(CAPACITY // 64) for _ in range(6)]
        c.gap = tuple(c.rng.choice([0.0, 0.3, 0.9]) for _ in range(3))
        for _ in range(120):
            what = c.rng.random()
            a = 64 * c.rng.choice(chunks) + c.rng.randrange(64)
            n = c.rng.choice([1, 1, 2, 5, 20, 70])
            run = [x for x in range(a, a + n) if x < CAPACITY]
            if what < 0.4:
                for x in run:
                    c.write(x)
            elif what < 0.75:
                for x in run:
                    c.read(x)
            else:
                for _ in range(n if n < 6 else 1):
                    c.block(4 * c.rng.choice(chunks) + c.rng.randrange(4))
            await c.step(c.rng.choice([0, 1, 5, 40]))
        await c.finish(60000)
        for ch in chunks:                       # nothing was lost
            for x in range(64):
                c.read(64 * ch + x)
        await c.finish(60000)
        clean(snap(dut), f"random mix {seed}")
        assert c.accepted["w"] > 300 and c.accepted["r"] > 300 and c.accepted["k"] > 20


@cocotb.test()
async def reset_forgets_everything(dut):
    """The same requests after a reset give the same commands in the same cycles, whatever the streams did before it, and
    whatever the registers held when the power came (PLUS=+verilator+rand+reset+1 or 2 with VLT_ARGS=--x-initial unique)."""
    def commands():
        v = lambda *names: tuple(int(getattr(dut, n).value) for n in names)
        row = v("ph_row_op", "ph_row_lane", "ph_row_pb", "ph_row_row") if int(dut.ph_row_v.value) else None
        return (v("hw_ready", "hr_ready", "kr_ready", "hd_valid", "kd_valid"),
                row if row is None or row[0] == 0 else row[:3],         # only an activate has a row address
                v("ph_col_p", "ph_col_wr", "ph_col_ap", "ph_col_pb", "ph_col_col", "ph_col_m") if int(dut.ph_col_v.value) else None)

    first = None
    for lap, last in enumerate((None, 23, 4, 8, 11, 2, 15, 19)):    # place of the last rows before the reset, in the order of the streams
        c = await client(dut, 13, w_hi=1)
        for i in range(192):                    # all three ports want rows before the first one can be opened
            c.write(64 * 24 * 30 + 64 * 5 + i)
            c.read(64 * 24 * 50 + 64 * 9 + i)
        for i in range(8):
            c.block(4 * (24 * 70 + 2) + i)
        log = []
        for _ in range(800):
            await c.cycle()
            log.append(commands())
        first = first or log
        for t, (old, new) in enumerate(zip(first, log)):
            assert old == new, f"lap {lap}: {new} instead of {old} in cycle {t}"
        assert sum(x[1] is not None for x in log) > 12 and sum(x[2] is not None for x in log) > 200, "too little traffic to show anything"
        await c.finish()
        for i in range(64):                     # and what the next reset has to forget
            c.write(64 * (24 * 90 + (last or 0)) + i)
            c.read(64 * (24 * 91 + (last or 0) + lap % 3) + i)
        await c.finish()
        clean(snap(dut), f"lap {lap}")


@cocotb.test()
async def tags(dut):
    """32 blocks on their way; every tag comes back once, words of a block are not mixed."""
    c = await client(dut, 5)
    for _ in range(300):
        c.block(c.rng.randrange(CAPACITY // 16))
    peak = 0
    while c.busy():
        await c.cycle()
        peak = max(peak, len(c.want_k))
    assert peak == 32 and len(c.blocks) == 300
    clean(snap(dut), "tags")


@cocotb.test()
async def same_block_again(dut):
    """Port K may ask for one block many times; each request gets its answer."""
    c = await client(dut, 6)
    for i in range(80):
        c.block(777 if i % 3 else 778)
    await c.finish()
    assert len(c.blocks) == 80
    clean(snap(dut), "same block")


@cocotb.test()
async def lone_write_is_sent(dut):
    """A single word does not stay in the write buffer for ever."""
    c = await client(dut, 7)
    c.write(4711)
    await c.finish()
    await cycles(400)
    s = snap(dut)
    assert s["dev_wr"] == 1 and s["w_pair"] == 1 and s["half"] == 1
    clean(s, "lone write")


@cocotb.test()
async def old_write_is_sent(dut):
    """Nor does it wait for ever behind a flood of reads."""
    await start(dut)
    drive(dut, on=6, mode=0, r_base=1 << 20)            # both read ports as fast as possible
    await cycles(3000)
    before = snap(dut)
    drive(dut, on=7, w_rate=1024)
    await cycles(4)
    drive(dut, on=6)
    limit = 16 * hbm4_cfg.controller(RATE, PRESET)["w_age"] + 1500
    for _ in range(limit // 20):
        await cycles(20)
        s = snap(dut)
        if s["n_w"] > before["n_w"] and 2 * s["w_pair"] - s["half"] + before["half"] - 2 * before["w_pair"] >= s["n_w"] - before["n_w"]:
            break
    else:
        raise AssertionError("a write still waits")
    clean(s, "old write")


async def measure(dut, n=20000, **traffic):
    assert await drain(dut), "traffic hangs"
    drive(dut, **{**dict(mode=0, r_base=1 << 20, k_base=1 << 18, k_size=1 << 18, w_rate=1024, r_rate=1024, k_rate=1024), **traffic})
    await cycles(5000)
    drive(dut, clear=1)
    await cycles(1)
    drive(dut, clear=0)
    a = snap(dut)
    await cycles(n)
    b = snap(dut)
    clean(b, str(traffic))
    return {**rates(a, b, n), "late": b["w_late_max"]}


@cocotb.test()
async def nobody_is_shut_out(dut):
    """Writes that hammer one bank pair cannot keep the reads of this or the next pairs waiting for ever."""
    c = await client(dut, 11)
    lap = 24 * 64
    for ahead in (0, 1, 4, 5):
        for i in range(64 * 70):
            c.write(lap * (40 + i // 64) + i % 64)
        await c.step(800)                       # the write buffer is full
        t = c.now
        for i in range(64):
            c.read(lap * 7 + 64 * ahead + i)
        while c.rq or c.want_r:
            assert c.now - t < 1900, f"reads {ahead} rows ahead are still waiting"
            await c.cycle()
        assert len(c.wq) > 100, "the writes ended too early to show anything"
        cocotb.log.info("reads %d rows ahead of the busy bank pair: done after %d cycles", ahead, c.now - t)
        del c.wq[1:]                            # the first one may be waiting at the port
        await c.finish()
    clean(snap(dut), "one busy bank pair")


@cocotb.test()
async def sustained_rates(dut):
    """Long streams come close to what pins, bank groups and turnarounds allow. With both ways open
    the faster stream overtakes the other in the banks once per lap, which costs a little more."""
    await start(dut)
    top = limits()
    for name, on, best, part in (("write", 1, top["write"], 0.99), ("read", 2, top["read"], 0.99), ("blocks", 4, top["read"], 0.97), ("both", 3, top["write_and_read"], 0.92)):
        r = await measure(dut, on=on)
        cocotb.log.info("%s: %.1f GB/s of %.1f", name, r["total"], best)
        assert r["total"] >= part * best, f"{name}: only {r['total']} of {best} GB/s"


@cocotb.test()
async def flash_never_waits(dut):
    """Weights come from flash at 192 GB/s while the ring or port K reads as fast as possible: all of them are written in time."""
    # The page buffer of the flash reader holds 4,096 words per channel (m4_slice.sv, SLOT_LG); 4 us of sensing take
    # 3,072 of them at 192 GB/s. Half of what is left may be needed to ride out a delay: 512 words.
    await start(dut)
    rest = limits()["read_beside_write_192"]
    for d in (0, 1, 4, 12, 20):                 # rows between the two streams at the start
        r = await measure(dut, n=30000, on=3, w_rate=768, r_base=(1 << 20) + 64 * d)
        cocotb.log.info("%d rows apart: write %.1f, at most %d words late, read %.1f of %.1f left by calculation", d, r["write"], r["late"], r["read"], rest)
        assert r["write"] >= 0.99 * 192, f"the flash stream is held up: {r['write']} GB/s"
        assert r["late"] <= 512, f"writes are {r['late']} words late"
        assert r["read"] >= 0.7 * rest, f"reads get {r['read']} of {rest} GB/s"
    # three streams have many ways to stand in each other's way, so many starting points
    beside = {("random blocks", 0): dict(on=5), ("successive blocks", 0): dict(on=5, k_seq=1)}
    for d in range(0, 24, 2):
        beside["both, k_seq %d" % (d // 2 % 2), d] = dict(on=7, k_seq=d // 2 % 2, r_base=(1 << 20) + 64 * d, k_base=(1 << 18) + 4 * (7 * d % 24))
    for (name, d), t in beside.items():
        beside[name, d] = r = await measure(dut, n=40000, w_rate=768, r_rate=300, **t)
        cocotb.log.info("beside %s, %d rows apart: write %.1f, at most %d words late, read %.1f, port K %.1f", name, d, r["write"], r["late"], r["read"], r["attention"])
    for (name, d), r in beside.items():
        assert r["write"] >= 0.99 * 192, f"{name}, {d} rows apart, hold up the flash stream: {r['write']} GB/s"
        assert r["late"] <= 512, f"writes are {r['late']} words late beside {name}, {d} rows apart"
        assert r["read"] + r["attention"] >= 0.5 * rest, f"{name}, {d} rows apart, get {r['read'] + r['attention']} of {rest} GB/s"
    # successive blocks run ahead of the writes from row to row; port K has to step aside (200 words late, 320 if it does not)
    late = beside["successive blocks", 0]["late"]
    assert late <= 256, f"successive blocks delay the writes by {late} words"


@cocotb.test()
async def ring_comes_first(dut):
    """A ring of 205 GB/s keeps its rate beside port K without a guaranteed share, and K gets a good part of the rest."""
    await start(dut)
    rest = limits()["attention_beside_ring_205"]
    for seq in (0, 1):
        got = [await measure(dut, n=30000, on=7, k_seq=seq, w_rate=410, r_rate=410, r_base=(1 << 20) + 64 * d) for d in (0, 5, 13)]
        mean = {k: sum(g[k] for g in got) / len(got) for k in ("write", "read", "attention")}
        cocotb.log.info("%s: write %.1f read %.1f, port K %.1f of %.1f left by calculation", "successive blocks" if seq else "random blocks", *mean.values(), rest)
        assert mean["write"] >= 0.98 * 102.5 and mean["read"] >= 0.98 * 102.5, f"ring falls behind: {mean}"
        assert mean["attention"] >= 0.5 * rest, f"port K gets {mean['attention']:.1f} of {rest} GB/s"


@cocotb.test()
async def share_of_port_k(dut):
    """Port K gets the part that k_share promises, and next to nothing without it when the ring is busy."""
    await start(dut)
    c = hbm4_cfg.controller(RATE, PRESET)
    for share, low, high in ((0, 0.0, 0.05), (26, 0.095, 0.14), (64, 0.24, 0.29), (102, 0.39, 0.44), (128, 0.49, 0.54)):
        r = await measure(dut, n=24000, on=7, o_k_share=share)
        part = r["attention"] / r["total"]
        cocotb.log.info("k_share %d/256: port K gets %.3f of %.1f GB/s, write %.1f read %.1f", share, part, r["total"], r["write"], r["read"])
        assert low <= part <= high, f"share {share}: {part:.3f}"
        assert r["read"] >= 0.9 * r["write"] * c["r_len"] / c["w_len"], "the reads of the ring starve"
    # No share is large enough to starve the ring. Between two write phases port K gets 31 blocks of 8 pairs
    # while writes are due, and before that what fits in until w_hi pairs have come in, half a pair per cycle.
    r = await measure(dut, n=40000, on=7, o_k_share=255)
    pairs = 31 * 8 + 2 * c["w_hi"] * CK_PER_CYCLE / 4
    cocotb.log.info("k_share 255/256: port K gets %.3f of %.1f GB/s, write %.1f read %.1f", r["attention"] / r["total"], r["total"], r["write"], r["read"])
    assert r["write"] >= 0.8 * r["attention"] * c["w_len"] / pairs, "the writes of the ring starve"
    assert r["read"] >= 0.8 * r["attention"] * c["r_len"] / pairs, "the reads of the ring starve"


@cocotb.test()
async def rows_do_not_wait(dut):
    """The other side of the timing rules: the distances are not much longer than they must be."""
    c = await client(dut, 8)
    drive(dut, trace_on=1)
    await c.step(3)
    for i in range(40):                         # one bank pair, a new row each time
        c.block(4 * (24 * i + 3))
    await c.finish()
    for i in range(12):
        for x in range(64):
            c.write(64 * (24 * i + 50) + x)
    await c.finish()
    await cycles(2000)
    drive(dut, trace_on=0)
    await cycles(3)
    cmd, _ = tc.load(next(Path(__import__("os").environ["WORK"]).glob("*.trace")))
    bank = cmd["sid"] * 16 + cmd["bg"] * 8 + cmd["ba"]
    gap = {"ACT-RD": [], "ACT-WR": [], "ACT-ACT": []}
    last = {}
    for t, k, b in zip(cmd["t"], cmd["kind"], bank):
        if k == tc.ACT:
            if b in last:
                gap["ACT-ACT"].append(t - last[b][0])
            last[b] = [t, True]
        elif k in (tc.RD, tc.RDA, tc.WR, tc.WRA) and last[b][1]:
            gap["ACT-RD" if k in (tc.RD, tc.RDA) else "ACT-WR"].append(t - last[b][0])
            last[b][1] = False
    # eight pairs of a block after tRCD, then tRTP and tRP; or tRC
    row = max(T["tRC"], T["tRCDRD"] + 1 + 7 * max(4, T["tCCDL"]) + T["tRTP"] + T["tRP"])
    least = {"ACT-RD": T["tRCDRD"] + 1, "ACT-WR": T["tRCDWR"] + 1, "ACT-ACT": row}
    slack = {"ACT-RD": 5, "ACT-WR": 5, "ACT-ACT": 16}   # controller cycles: rounding, lockstep and queue
    for k, v in gap.items():
        lost = (min(v) - least[k]) / CK_PER_CYCLE
        cocotb.log.info("%s: shortest %d clocks, rule %d, %.1f cycles more", k, min(v), least[k], lost)
        assert 0 <= lost <= slack[k], f"{k}: {lost:.1f} cycles too long"


@cocotb.test()
async def refresh_keeps_up(dut):
    """Twice the refresh rate, idle and under full load: every bank gets its share, also with one block read for ever."""
    n = 60000
    for on, blocks in ((0, 1), (3, 1), (4, 1 << 16), (7, 1 << 16), (4, 1), (7, 1)):
        await start(dut, t_refi=81)
        drive(dut, trace_on=1, mode=0, r_base=1 << 20, k_base=1 << 18, k_size=blocks, on=on)
        await cycles(n)
        s = snap(dut)
        clean(s, f"refresh, traffic {on}, {blocks} blocks")
        drive(dut, trace_on=0, on=0)
        await cycles(3)
        due = n * 1.0 / (81 * 24)
        # word pairs: one refresh command per bank and pair
        got = s["dev_refpb"] / 48
        cocotb.log.info("traffic %d, %d blocks: %.1f refreshes per bank, %.1f due, %d forced", on, blocks, got, due, s["ref_late"])
        assert got >= due - 72 / 24 - 1, "refresh falls behind"


@cocotb.test()
async def outputs_after_reset(dut):
    """Reset in the middle of traffic: nothing comes out by itself afterwards, new traffic works."""
    await start(dut)
    drive(dut, on=7, mode=0, r_base=1 << 20)
    await cycles(3000)
    drive(dut, on=0)
    dut.rst_n.value = 0
    await cycles(5)
    dut.rst_n.value = 1
    await cycles(5)
    for _ in range(300):
        await FallingEdge(dut.clk)
        assert not int(dut.hd_valid.value) and not int(dut.kd_valid.value), "data after reset"
    c = await client(dut, 9)
    for i in range(200):
        c.write(1000 + i)
        c.read(1000 + i)
    await c.finish()
    clean(snap(dut), "after reset")
