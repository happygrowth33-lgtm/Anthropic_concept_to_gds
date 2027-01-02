"""Port K of hbm_ctrl asks for single words of a block: is every wanted word there once, in rising order, with its place, its tag and
the mark of the last one, and nothing else?

The reference is the rule in words: the answer to a request is the list of the set bits of its mask, lowest first; every word has a value that
it had when the request was taken or later. Two forms of it: the Python client of test_ctrl.py (small cases, every cycle looked at) and the check
inside tb_hbm.sv (long random traffic at full speed).
DUT=whole runs the same tests on the controller of before behind a filter; only `only_what_is_needed` does not hold there.
"""
import itertools
import os

import cocotb
from cocotb.triggers import ClockCycles

from bench import CAPACITY, COUNT, KINDS, N_PC, clean, cycles, drain, drive, snap, start
from test_ctrl import client

WHOLE = os.environ.get("DUT") == "whole"
EVEN, ODD, ALL = 0x5555, 0xAAAA, 0xFFFF
EDGES = [1, 2, 3, 0x8000, 0x4000, 0xC000, EVEN, ODD, 0x00FF, 0xFF00, 0x7FFF, 0xFFFE, 0x0180, 0x8001, 0x4001, 0x8002, ALL]
LAP = 24 * 4                                    # blocks after which the same bank pair comes again


def masks(rng, n):
    """n masks: 1 to 16 words, the number equally likely"""
    out = []
    for _ in range(n):
        m = 0
        for w in rng.sample(range(16), rng.randint(1, 16)): m |= 1 << w
        out.append(m)
    return out


async def quiet(c, n=300):
    """Nothing comes that nobody asked for."""
    await c.step(n)
    assert not c.want_k and not c.want_r


@cocotb.test()
async def every_mask_of_one_and_two(dut):
    """All 16 single words, all 120 pairs of words and some special masks, in random blocks, as fast as they are taken."""
    c = await client(dut, 21)
    todo = [1 << i for i in range(16)] + [1 << i | 1 << j for i, j in itertools.combinations(range(16), 2)] + EDGES + masks(c.rng, 60)
    c.rng.shuffle(todo)
    for m in todo:
        c.block(c.rng.randrange(CAPACITY // 16), m)
    peak = 0
    while c.busy():
        await c.cycle()
        peak = max(peak, len(c.want_k))
    assert peak == 32 and len(c.blocks) == len(todo)
    await quiet(c)
    s = snap(dut)
    assert s["n_kd"] == sum(m.bit_count() for m in todo), "words came that nobody asked for, or some are missing"
    clean(s, "every mask")


@cocotb.test(skip=WHOLE)
async def only_what_is_needed(dut):
    """One request at a time: as many reads as words, one bank opened for words of one parity, two for both, never more."""
    c = await client(dut, 22)
    for m in [1 << i for i in range(16)] + EDGES + masks(c.rng, 25):
        await c.finish()
        a = snap(dut)
        c.block(c.rng.randrange(CAPACITY // 16), m)
        await c.finish()
        await c.step(80)
        b = snap(dut)
        reads, acts = b["dev_rd"] - a["dev_rd"], b["dev_act"] - a["dev_act"]
        assert reads == m.bit_count(), f"mask {m:04x}: {reads} reads for {m.bit_count()} words"
        assert acts == bool(m & EVEN) + bool(m & ODD), f"mask {m:04x}: {acts} banks opened"
    clean(snap(dut), "only what is needed")


@cocotb.test()
async def collisions(dut):
    """Random masks in few rows, some of them in one bank pair, beside port R and behind writes to the same words, with pauses on every port."""
    for seed in range(8):
        c = await client(dut, 30 + seed, idle=[32, 1, 4, 200, 32, 2, 8, 32][seed], k_share=[0, 128, 0, 51, 255, 64, 255, 0][seed], w_hi=[96, 1, 100, 8, 64, 30, 96, 1][seed],
                         w_len=[128, 1, 4, 64, 255, 16, 128, 2][seed], r_len=[16, 1, 200, 16, 32, 4, 16, 0][seed], r_burst=[16, 1, 4, 31, 8, 2, 16, 3][seed])
        chunks = [[0, 24, 48], [5], [3, 27, 4, 28], [c.rng.randrange(CAPACITY // 64) for _ in range(6)]][seed % 4]         # rows of 64 words
        c.gap = tuple(c.rng.choice([0.0, 0.0, 0.3, 0.9]) for _ in range(3))
        want = 0
        for _ in range(90):
            ch, what = c.rng.choice(chunks), c.rng.random()
            a = 64 * ch + c.rng.randrange(64)
            run = [x for x in range(a, a + c.rng.choice([1, 1, 2, 5, 20])) if x < CAPACITY]
            if what < 0.35:                     # a write and at once requests for its words
                for x in run:
                    c.write(x)
                    if c.rng.random() < 0.4:
                        c.block(x // 16, 1 << x % 16 | c.rng.choice([0, 0, 1 << c.rng.randrange(16), c.rng.getrandbits(16)]))
                        want += 1
            elif what < 0.5:
                for x in run:
                    c.read(x)
            else:
                for m in masks(c.rng, c.rng.choice([1, 2, 6])) + c.rng.choices([1 << i for i in range(16)], k=c.rng.choice([0, 1, 5])):
                    c.block(4 * c.rng.choice(chunks) + c.rng.randrange(4), m)
                    want += 1
            await c.step(c.rng.choice([0, 0, 1, 5, 40]))
        await c.finish(60000)
        assert len(c.blocks) == want
        await quiet(c, 100)
        clean(snap(dut), f"collisions {seed}")


@cocotb.test()
async def newest_word(dut):
    """A word is written and asked for in the same cycle, up to three cycles before or after, and written again and again."""
    c = await client(dut, 23)
    for lead in range(-3, 4):                   # the request comes `lead` cycles after the write
        for a in (64 * 300 + 7, 64 * 300 + 8, 64 * 324 + 7, 64 * 300 + 63):
            m = 1 << a % 16 | c.rng.choice([0, 1 << c.rng.randrange(16)])
            for _ in range(3):
                while c.busy():
                    await c.cycle()
                await c.step(c.rng.randrange(1, 60))
                if lead < 0:
                    c.block(a // 16, m)
                    await c.step(-lead)
                    c.write(a)
                else:
                    c.write(a)
                    if lead:
                        await c.step(lead)
                    c.block(a // 16, m)
    for i in range(60):
        c.write(64 * 77 + 5)
        c.block(4 * 77, 1 << 5 | (1 << i % 16 if i % 3 else 0))
    await c.finish()
    clean(snap(dut), "newest word")


@cocotb.test()
async def behind_a_waiting_write(dut):
    """The write port is closed, and the write that waits there is newer than everything inside. A request for its word gets its value, whether the request
    is taken before the write or not; so do requests for other words of its block and its row."""
    c = await client(dut, 27)
    closed, few = 0, [64 * c.rng.randrange(CAPACITY // 64) for _ in range(5)]
    for i in range(700):                        # single words in many rows close the write port again and again
        row = few[i % 5] if i % 3 == 0 else 64 * c.rng.randrange(CAPACITY // 64)
        a = row + c.rng.randrange(64)
        if i % 7 == 0:
            c.write(a)                          # twice in a row: the second one waits while the first is inside
        c.write(a)
        if i % 5 == 0:
            c.block(c.rng.choice(few) // 16, 1 << c.rng.randrange(16))
        for _ in range(c.rng.choice([1, 1, 2, 4])):
            c.block(a // 16, 1 << a % 16 | c.rng.choice([0, 0, 1 << c.rng.randrange(16), c.rng.getrandbits(16)]))
        if i % 4 == 0:
            c.block((a ^ 16) // 16, c.rng.randrange(1, 1 << 16))
        while c.wq or len(c.kq) > c.rng.choice([0, 0, 3]):
            await c.cycle()
            closed += c.held[0]
    await c.finish()
    cocotb.log.info("the write port was closed in %d cycles; %d requests were taken before the write to their block", closed, c.behind)
    assert closed > 1000, "the write port was hardly ever closed"
    clean(snap(dut), "behind a waiting write")


@cocotb.test()
async def writes_to_its_row_never_end(dut):
    """Writes to one row at full speed, for ever: requests for words of this row, of another row of its bank pair and of others end all the same, and so do reads of port R."""
    for wide in (1, 2, 16, 64, 3 * 64):         # so many words again and again: three rows are three bank pairs
        c = await client(dut, 28)
        row = 64 * 24 * 40
        for i in range(30000):
            c.write(row + i % wide)
        await c.step(600)
        took = {}
        for what, a in dict(its_row=row + wide // 2, its_banks=64 * 24 * 41 + 3, elsewhere=64 * (24 * 41 + 7) + 5, port_R=row + wide // 2).items():
            n, t = len(c.blocks) + len(c.lat_r), c.now
            if what == "port_R":
                c.read(a)
            else:
                c.block(a // 16, 1 << a % 16)
            while len(c.blocks) + len(c.lat_r) == n:
                assert c.now - t < 9000, f"{wide} words written for ever, {what}: still waiting after {c.now - t} cycles"
                assert c.wq, "the writes ended too early to show anything"
                await c.cycle()
            took[what] = c.now - t
        cocotb.log.info("%d words written for ever: ends after %s cycles", wide, took)
        c.wq.clear()
        await c.finish()
        clean(snap(dut), f"{wide} words written for ever")


@cocotb.test()
async def one_block_many_requests(dut):
    """One block is asked for again and again with one word, with others and with all; every request has its own answer."""
    c = await client(dut, 24)
    todo = [(777, m) for m in [1 << 5] * 40 + [1 << i for i in range(16)] + [ALL, EVEN, ODD] * 5 + masks(c.rng, 40)] + [(778, m) for m in masks(c.rng, 20)]
    c.rng.shuffle(todo)
    for b, m in todo:
        c.block(b, m)
    await c.finish()
    assert len(c.blocks) == len(todo)
    await quiet(c)
    clean(snap(dut), "one block")


@cocotb.test()
async def a_flood_on_one_row_ends(dut):
    """Single words of one row keep coming; a request for another row of the same bank and a refresh of it get their turn."""
    c = await client(dut, 25, t_refi=81)
    worst = 0
    for other in (LAP, 5 * LAP + 1):
        n0 = len(c.blocks)
        for i in range(3000):
            c.block(4000 + c.rng.randrange(4), 1 << c.rng.randrange(0, 16, 2))
        await c.step(400)
        c.kq.insert(1, (4000 + other, 1 << 6))
        t = c.now
        while not any(b == 4000 + other for b, _ in c.blocks[n0:]):
            assert c.now - t < 3000, "a request for another row of this bank is still waiting"
            await c.cycle()
        worst = max(worst, c.now - t)
        assert len(c.kq) > 100, "the flood ended too early to show anything"
        del c.kq[1:]
        await c.finish()
    cocotb.log.info("a request beside a flood on one row of its bank waits %d cycles at most", worst)
    clean(snap(dut), "flood")


@cocotb.test()
async def reset_in_the_middle(dut):
    """A reset while words are on their way: none of them comes afterwards, and the masks of before are forgotten."""
    for kind in (2, 6):
        await start(dut)
        drive(dut, on=7, mode=0, r_base=1 << 20, k_kind=kind)
        await cycles(2000 + 37 * kind)
        drive(dut, on=0)
        dut.rst_n.value = 0
        await cycles(5)
        dut.rst_n.value = 1
        await ClockCycles(dut.clk, 5)
        c = await client(dut, 26)
        await quiet(c)
        for m in EDGES + masks(c.rng, 30):
            c.block(c.rng.randrange(CAPACITY // 16), m)
        await c.finish()
        await quiet(c)
        clean(snap(dut), f"after reset, kind {kind}")


@cocotb.test()
async def tags_again_at_once(dut):
    """Long random traffic at full speed: a tag is asked with again in the very cycle of its last word, or in the next one; few and all tags; ports R and W beside it."""
    total = 0
    for kind, most, low, swift, on, mode, size in ((2, 1, 1, 1, 4, 0, 65536), (2, 2, 1, 1, 7, 0, 65536), (6, 1, 1, 1, 7, 2, 200), (9, 3, 1, 1, 7, 2, 1024), (2, 32, 0, 1, 7, 0, 65536),
                                                   (9, 32, 0, 1, 7, 2, 5000), (4, 32, 1, 0, 6, 0, 65536), (6, 32, 0, 1, 7, 2, 64), (3, 32, 0, 1, 5, 2, 200), (7, 32, 0, 1, 4, 0, 65536)):
        await start(dut, k_share=[0, 128, 255][total % 3])
        drive(dut, on=on, mode=mode, size=size, r_base=1 << 20, k_base=0 if mode == 2 else 1 << 17, k_size=max(1, size // 16), k_kind=kind, k_max=most, k_low=low, k_swift=swift)
        await cycles(9000)
        assert await drain(dut), f"kind {KINDS[kind]}: traffic hangs, {({k: snap(dut)[k] for k in COUNT})}"
        s = snap(dut)
        clean(s, f"kind {KINDS[kind]}, {most} tags")
        assert s["n_kq"] == s["n_kf"] > 3 and s["n_r"] == s["n_d"]
        cocotb.log.info("%s, %d tags: %d requests, %d words", KINDS[kind], most, s["n_kf"], s["n_kd"])
        total += 1


@cocotb.test()
async def refresh_keeps_up_beside_pieces(dut):
    """Twice the refresh rate beside single words: every bank gets its share, also with one block or one row read for ever."""
    n = 40000
    for on, blocks, kind in ((4, 1 << 16, 2), (7, 1 << 16, 4), (4, 1, 2), (7, 4, 6)):
        await start(dut, t_refi=81)
        drive(dut, mode=0, r_base=1 << 20, k_base=1 << 18, k_size=blocks, on=on, k_kind=kind, k_swift=1)
        await cycles(n)
        s = snap(dut)
        clean(s, f"refresh, traffic {on}, {blocks} blocks")
        due, got = n / (81 * 24), s["dev_refpb"] / 48
        cocotb.log.info("traffic %d, %s in %d blocks: %.1f refreshes per bank, %.1f due, %d forced", on, KINDS[kind], blocks, got, due, s["ref_late"])
        assert got >= due - 72 / 24 - 1, "refresh falls behind"


async def rate(dut, n, warm=6000, **traffic):
    """requests of port K, words written and read per 1000 cycles, and the longest time that a read stands at port R"""
    assert await drain(dut)
    drive(dut, **{**dict(on=0, mode=0, size=1 << 16, w_base=0, r_base=1 << 20, k_base=1 << 17, k_size=1 << 17, w_rate=1024, r_rate=1024), **{k: v for k, v in traffic.items() if not k.startswith("o_")}})
    dut.o_k_share.value = traffic.get("o_k_share", 0xFFFF)
    await cycles(warm)
    drive(dut, clear=1)
    await cycles(1)
    drive(dut, clear=0)
    a = snap(dut)
    await cycles(n)
    b = snap(dut)
    clean(b, str(traffic))
    return [round(1000 * (b[k] - a[k]) / n, 1) for k in ("n_kf", "n_w", "n_d")] + [b["r_wait_max"]]


@cocotb.test(skip=WHOLE)
async def share_of_single_words(dut):
    """k_share = part of the data time that port K gets for sure: beside two full streams it makes at least that part of the requests that it makes alone; the rest stays with the streams."""
    await start(dut)
    bad = []
    for kind in ("all", "one", "two_same_parity", "pair", "entry"):
        k = KINDS.index(kind)
        alone = (await rate(dut, 12000, on=4, k_kind=k))[0]
        ring = sum((await rate(dut, 20000, on=3))[1:3])
        for share in (51, 128):
            r = await rate(dut, 30000, on=7, k_kind=k, o_k_share=share)
            got, left = r[0] / alone / (share / 256), (r[1] + r[2]) / ring / (1 - share / 256)
            cocotb.log.info("%s, share %d: %.1f requests per us, alone %.1f: %.2f of what is guaranteed; the streams keep %.2f of their part", kind, share, r[0], alone, got, left)
            if got < 0.85 or left < 0.75:             # whole blocks today: 1.01 and 0.79 with share 128
                bad.append((kind, share, round(got, 2), round(left, 2)))
    assert not bad, f"share not kept: {bad}"


@cocotb.test(skip=WHOLE)
async def ring_beside_single_words(dut):
    """Without a share single words live from what the ring leaves: 102.5 + 102.5 GB/s go on, and port K still gets something."""
    await start(dut)
    for kind in ("one", "pair", "entry", "random"):
        k, w, r, wait = await rate(dut, 30000, on=7, k_kind=KINDS.index(kind), w_rate=410, r_rate=410, o_k_share=0)
        cocotb.log.info("%s: ring %.0f + %.0f GB/s, %.1f requests per us, a read stands at the port for %d cycles at most", kind, w * 0.256, r * 0.256, k, wait)
        assert min(w, r) > 0.97 * 400.4, f"{kind}: the ring gets {w} and {r} words per us instead of 400"
        assert k > 2, f"{kind}: port K gets nothing"
