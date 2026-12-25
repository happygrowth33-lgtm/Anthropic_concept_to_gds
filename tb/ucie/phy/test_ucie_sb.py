"""Sideband: serial format, parity, silence, credits, who goes first, what happens to broken packets."""
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

import ucie_ref as ref
from record import SHIFT, save

BIT_TIMES_OF_SILENCE = 32
OPS = sorted(ref.WITH_DATA | ref.WITHOUT)


async def reset(dut):
    for s in (dut.clock, dut.q_valid, dut.q_msg, dut.q_info, dut.q_has, dut.q_data, dut.a_cfg, dut.a_vld, dut.rx_data, dut.rx_en, dut.b_crd):
        s.value = 0
    dut.rst_n.value = 1
    await Timer(1, "ps")
    dut.rst_n.value = 0                         # an edge, so that registers without a clock are reset as well
    cocotb.start_soon(Clock(dut.clk, 1000, unit="ps").start())
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1


def packet(rng, dst=ref.ADAPTER, op=None):
    """Any packet an adapter may send: (header without parity, data or None)."""
    op = rng.choice(OPS) if op is None else op
    h = op | rng.getrandbits(1) << 5 | rng.getrandbits(13) << 14 | rng.getrandbits(27) << 29 | (dst & 7) << 56 | rng.getrandbits(1) << 61
    return h, rng.choice([0, 2**64 - 1, rng.getrandbits(64), rng.getrandbits(64)]) if op in ref.WITH_DATA else None


class Wire:
    """Reads the serial output: groups of 64 bits with their first and last cycle."""

    def __init__(self, dut):
        self.dut, self.n, self.groups, self.enables = dut, 0, [], []
        cocotb.start_soon(self.run())

    async def run(self):
        bits, first, last = [], 0, None
        while True:
            await RisingEdge(self.dut.clk)
            self.n += 1
            en = int(self.dut.tx_en.value)
            self.enables.append(en)
            if not en:
                continue
            if bits:
                assert self.n - last <= 2, f"hole of {self.n - last} cycles inside a group"
            else:
                # the last bit takes its time as well: 33 bit-times of 1.25 cycles from its start
                assert last is None or self.n - last >= (BIT_TIMES_OF_SILENCE + 1) * 5 // 4, f"only {self.n - last} cycles since the last bit"
                first = self.n
            bits.append(int(self.dut.tx_data.value))
            last = self.n
            if len(bits) == 64:
                self.groups.append((sum(b << i for i, b in enumerate(bits)), first, last))
                bits = []

    def packets(self):
        """(header, data, first cycle), parity checked."""
        out, g = [], list(self.groups)
        while g:
            h, first, _ = g.pop(0)
            assert ref.parity(h & (2**63 - 1)) == 0, f"header parity of {h:016x}"
            d = None
            if h & 31 in ref.WITH_DATA:
                if not g:
                    break                       # the data is still on its way
                d = g.pop(0)[0]
            assert ref.parity(d or 0) == h >> 63, f"data parity of {h:016x} {d}"
            out.append((h, d, first))
        return out


@cocotb.test()
async def send(dut):
    """The adapter sends as fast as its credits allow, the PHY now and then: both come through, whole, in
    order, the PHY before the adapter whenever both wait."""
    rng = random.Random(2 + SHIFT)
    await reset(dut)
    wire = Wire(dut)
    credits, sent, words, mine, mine_at = 4, [], [], [], []
    busy, taken = False, 0
    for n in range(60_000):
        await RisingEdge(dut.clk)
        credits += int(dut.a_crd.value)
        taken += int(dut.a_crd.value)
        assert credits <= 4, "more credits than slots"
        if int(dut.q_done.value):
            busy = False
            dut.q_valid.value = 0
        if not words and credits and len(sent) < 60 and rng.random() < 0.5:
            h, d = packet(rng)
            sent.append((h, d))
            credits -= 1
            words = [h & 0xFFFFFFFF, h >> 32] + ([d & 0xFFFFFFFF, d >> 32] if d is not None else [])
        go = bool(words) and rng.random() < 0.8
        dut.a_vld.value = go
        dut.a_cfg.value = words.pop(0) if go else rng.getrandbits(32)
        if not busy and len(mine) < 40 and rng.random() < 0.004:
            busy = True
            code, sub, info, d = rng.getrandbits(8), rng.getrandbits(8), rng.getrandbits(16), rng.choice([None, rng.getrandbits(64)])
            mine.append((ref.message(code, sub, info, d), d))
            mine_at.append(wire.n)
            for s, v in ((dut.q_msg, code << 8 | sub), (dut.q_info, info), (dut.q_has, d is not None), (dut.q_data, d or 0), (dut.q_valid, 1)):
                s.value = v
        if len(sent) == 60 and len(mine) == 40 and not words and not busy and taken == 60:
            break
    for _ in range(300):
        await RisingEdge(dut.clk)
    got = wire.packets()
    phy = [(h, d) for h, d, _ in got if h >> 56 & 3 == 2]
    ada = [(h, d) for h, d, _ in got if h >> 56 & 3 != 2]
    assert phy == mine
    assert ada == [(ref.with_parity(h, d), d) for h, d in sent]
    assert credits == 4 and taken == 60
    # a message of the PHY waits for one packet at most: 192 bits and their silence
    starts = [f for h, _, f in got if h >> 56 & 3 == 2]
    worst = max(f - a for f, a in zip(starts, mine_at))
    dut._log.info(f"message of the PHY waits at most {worst} cycles")
    save(message_of_the_phy_waits_cycles=worst)
    assert worst <= 2 * (64 + 32) * 5 / 4 + 10
    # 800 Mbit/s: never five bits in five cycles, and four of them within a group
    e = wire.enables
    assert all(sum(e[i:i + 5]) <= 4 for i in range(len(e) - 5))
    assert all(last - first in (78, 79) for _, first, last in wire.groups)


@cocotb.test()
async def clock_pattern(dut):
    """SBINIT: 64 bits 0101..., 32 of silence, again and again; packets wait."""
    await reset(dut)
    wire = Wire(dut)
    dut.clock.value = 1
    dut.q_valid.value = 1
    dut.q_msg.value = 0x9100
    sent = 0
    for _ in range(1000):
        await RisingEdge(dut.clk)
        sent += int(dut.clock_sent.value)
    assert sent >= 7 and all(g == 0xAAAA_AAAA_AAAA_AAAA >> 1 for g, _, _ in wire.groups)
    dut.clock.value = 0
    for _ in range(300):
        await RisingEdge(dut.clk)
    assert wire.groups[-1][0] == ref.message(0x91, 0)


class Sender:
    """Drives the serial input like the other die would, with holes of up to five cycles and the least silence."""

    def __init__(self, dut, rng):
        self.dut, self.rng = dut, rng

    async def silence(self, n):
        self.dut.rx_en.value = 0
        for _ in range(n):
            await RisingEdge(self.dut.clk)

    async def group(self, bits, silence=40):
        for i in range(64):
            while self.rng.random() < 0.2:
                await self.silence(1)
            self.dut.rx_en.value = 1
            self.dut.rx_data.value = bits >> i & 1
            await RisingEdge(self.dut.clk)
        await self.silence(silence)

    async def packet(self, h, d, flip=None):
        """flip: number of the bit that arrives wrong, 64 and up in the data."""
        await self.group(h ^ (1 << flip if flip is not None and flip < 64 else 0))
        if d is not None:
            await self.group(d ^ (1 << flip - 64 if flip is not None and flip >= 64 else 0))


class Taker:
    """Takes what the receiver hands out. Gives a credit back after a while."""

    def __init__(self, dut, rng):
        self.dut, self.rng, self.phy, self.adapter, self.errs, self.clocks = dut, rng, [], [], 0, 0
        self.hold = False                       # no credits any more
        cocotb.start_soon(self.run())

    async def run(self):
        d, words, back = self.dut, [], []
        while True:
            await RisingEdge(d.clk)
            self.errs += int(d.err.value)
            self.clocks += int(d.clock_seen.value)
            if d.m_valid.value == 1:
                self.phy.append((int(d.m_msg.value), int(d.m_info.value), int(d.m_data.value)))
            if d.b_vld.value == 1:
                words.append(int(d.b_cfg.value))
                if len(words) == (4 if words[0] & 31 in ref.WITH_DATA else 2):
                    self.adapter.append((words[0] | words[1] << 32, words[2] | words[3] << 32 if len(words) == 4 else None))
                    words = []
                    back.append(self.rng.randint(0, 200))
            else:
                assert not words, "hole inside a packet"
            back = [max(b - 1, 0) for b in back]
            give = bool(back) and back[0] == 0 and not self.hold
            d.b_crd.value = give
            if give:
                back.pop(0)


@cocotb.test()
async def receive(dut):
    """Packets for the PHY and the adapter; some with one wrong bit. A broken one never gets out, one that
    follows a good one always does, once, in order."""
    rng = random.Random(3 + SHIFT)
    await reset(dut)
    s, t = Sender(dut, rng), Taker(dut, rng)
    want_phy, want_ada, broken, before = [], [], 0, False
    for k in range(250):
        for_phy = rng.random() < 0.5 or k == 1
        if for_phy:
            code, sub, info, d = rng.getrandbits(8), rng.getrandbits(8), rng.getrandbits(16), rng.choice([None, rng.getrandbits(64)])
            d = None if k == 1 else d
            h = ref.message(code, sub, info, d)
        else:
            h, d = packet(rng)
            h = ref.with_parity(h, d)
        size = 128 if d is not None else 64
        flip = 63 if k == 1 else rng.randrange(size) if rng.random() < 0.2 else None    # 63: only dp says that something is wrong
        await s.packet(h, d, flip)
        if flip is not None:
            broken += 1
        else:                                   # the length of a broken packet is not known for sure, so the next one may be lost
            (want_phy if for_phy else want_ada).append((not before, (code << 8 | sub, info, d) if for_phy else (h, d)))
        before = flip is not None
    await s.silence(300)

    def compare(got, want, what):
        i = 0
        for sure, w in want:
            if i < len(got) and got[i][:len(w)] == w or (i < len(got) and w[-1] is None and got[i][:-1] == w[:-1]):
                i += 1
            else:
                assert not sure, f"{what}: {w} did not get out"
        assert i == len(got), f"{what}: something came out that nobody sent: {got[i]}"
    compare(t.phy, want_phy, "PHY")
    compare(t.adapter, want_ada, "adapter")
    dut._log.info(f"{broken} broken packets, {t.errs} reported")
    assert broken <= t.errs <= broken * 2


@cocotb.test()
async def back_in_step(dut):
    """Bits get lost or doubled, or a packet breaks off: the next packet after a silence is read right."""
    rng = random.Random(4 + SHIFT)
    await reset(dut)
    s, t = Sender(dut, rng), Taker(dut, rng)
    for k in range(30):
        n = rng.choice([1, 5, 63, 65, 40])
        for i in range(n):
            dut.rx_en.value = 1
            dut.rx_data.value = 0
            await RisingEdge(dut.clk)
        await s.silence(40)
        before = len(t.phy)
        await s.packet(ref.message(0x95, k), None)
        await s.packet(ref.message(0xB5, k, 7, k), k)
        assert [m[0] for m in t.phy[before:]][-1] == 0xB500 | k, f"round {k} after {n} bits"
        assert len(t.phy) - before == 2 or n == 65


@cocotb.test()
async def no_credit(dut):
    """An adapter that gives nothing back gets four packets; the others are counted as lost; the PHY gets all."""
    rng = random.Random(5 + SHIFT)
    await reset(dut)
    s, t = Sender(dut, rng), Taker(dut, rng)
    t.hold = True
    all_ = [packet(rng) for _ in range(10)]
    for k, (h, d) in enumerate(all_):
        await s.packet(ref.with_parity(h, d), d)
        await s.packet(ref.message(0x95, k), None)
    await s.silence(300)
    assert t.adapter == [(ref.with_parity(h, d), d) for h, d in all_[:4]]
    assert [m[0] & 255 for m in t.phy] == list(range(10)) and t.errs == 6
    t.hold = False
    await s.silence(1000)
    h, d = packet(rng)
    await s.packet(ref.with_parity(h, d), d)
    await s.silence(100)
    assert t.adapter[-1] == (ref.with_parity(h, d), d) and len(t.adapter) == 5


@cocotb.test()
async def clock_pattern_seen(dut):
    """Two patterns in a row are seen, one is not; none of it gets out as a packet."""
    rng = random.Random(6 + SHIFT)
    await reset(dut)
    s, t = Sender(dut, rng), Taker(dut, rng)
    p = 0x5555_5555_5555_5555
    await s.group(p)
    await s.packet(ref.message(0x91, 0), None)
    await s.group(p)
    assert t.clocks == 0
    await s.group(p)
    await s.silence(20)
    assert t.clocks == 1
    await s.group(p ^ 1 << 33)
    await s.group(p)
    await s.silence(20)
    assert t.clocks == 1
    assert len(t.phy) == 1 and not t.adapter
