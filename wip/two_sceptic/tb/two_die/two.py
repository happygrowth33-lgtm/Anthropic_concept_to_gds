"""What stands around the two dies in the tests of tb_two.sv: the pins of the stack, the control processor of the compute die with its chain of
registers, the loading of the flash, and the attention part, which gives activations and choices and takes the sums.

The network of experts, its reference and the files are those of tb/engine (net.py, ref_engine.py, test_engine.py).
"""
import os
import random
from pathlib import Path

import cocotb
import numpy as np
import test_engine as eng
from cocotb.triggers import Lock, Timer
from cocotb.utils import get_sim_time
from net import Net, Shape
from test_dispatch import pack, spaces

import m4

WORK = Path(os.environ["WORK"])
P = {k: int(v) for k, v in (a.split("=") for a in os.environ["ENG_PARAMS"].split(",") if a)}
NCH, PL_LG, BLK_LG, LB_W, HA_W = (P.get(k, v) for k, v in (("NCH", 2), ("PL_LG", 4), ("BLK_LG", 4), ("LB_W", 2), ("HA_W", 13)))
PAGES = 1 << PL_LG + BLK_LG + LB_W                                      # of a channel
# registers beside the link of the compute die (npu_link_csr, npu_link_events), registers of the base die
CTL, STAT, LOW, HIGH, GO, CNT, EVT = 0x8000, 0x8004, 0x8008, 0x800C, 0x8010, 0x8040, 0x4000
WRITE, MMIO, WIDE = 1 << 31, 1 << 30, 1 << 29
FROM_BASE, READY, DOWN, ERROR = 1 << 4, 1 << 16, 1 << 17, 1 << 18       # of STAT: interrupt of the base die, state of the link
COUNTERS = ("tx flits", "rx flits", "replays", "repeated", "nops", "crc errors", "sequence errors", "idle", "retrains", "sideband errors")
VOLT_OK, CAUSE, LINK = 0x240, 0x25C, 0x300                              # always-on
BUCC, BUCSTS, BUCR, VID, GEO, FIOSZ, MAXDLU, RDCFG, BLKCFG, WRCFG, STATUS, ISTAT, IMASK, NERR = (
    0x00C, 0x010, 0x014, 0x300, 0x304, 0x03C, 0x318, 0x330, 0x334, 0x33C, 0x350, 0x370, 0x374, 0x380)
RESET_KEY = 0x48424600                                                  # BUCR[31:8]
CAUSES = 0x3F7                                                          # of the interrupt: all that need somebody, as in tb/hbf_client/host.py, and the link


class Stuck(AssertionError):
    """Nothing moves any more in the engine."""


def now():
    return get_sim_time("ns")


class Two:
    def __init__(self, dut):
        self.dut, self.rng = dut, random.Random(cocotb.RANDOM_SEED)
        self.all = range(NCH)
        self.mirror = {}
        self.chain = Lock()
        self.side_lock = [Lock() for _ in self.all]

    def log(self, text):
        """For the reader, and for run.py, which keeps it with the results."""
        self.dut._log.info(text)
        with open(WORK / "said.txt", "a") as f:
            f.write(text + "\n")

    # ------------------------------------------------------------ signals with one field per channel
    def get(self, name, c=None):
        h = getattr(self.dut, name)
        if c is None:
            return int(h.value)
        w = len(h) // NCH
        return int(h.value) >> w * c & (1 << w) - 1

    def put(self, name, value, c=None):
        h = getattr(self.dut, name)
        w = len(h) // NCH
        old = self.mirror.get(name, 0)
        for i in self.all if c is None else [c]:
            old = old & ~((1 << w) - 1 << w * i) | value << w * i
        self.mirror[name] = old
        h.value = old

    def turn(self, name, c=None):
        """A signal that means something when it changes."""
        self.mirror[name] = self.mirror.get(name, 0) ^ (1 if c is None else 1 << c)
        getattr(self.dut, name).value = self.mirror[name]

    async def every(self, job, channels=None):
        tasks = [cocotb.start_soon(job(c)) for c in (self.all if channels is None else channels)]
        return [await t for t in tasks]

    async def until(self, what, ns, why, step=50):
        t0 = now()
        while not what():
            assert now() - t0 < ns, f"not within {ns} ns: {why() if callable(why) else why}"
            await Timer(step, "ns")
        return now() - t0

    # ------------------------------------------------------------ registers: the chain through the strips, and the sideband behind it
    async def reg(self, c, addr, data=None):
        """One word of the control processor for strip c. Returns what the register held."""
        d = self.dut
        async with self.chain:
            old = self.get("n_ca")
            d.cs.value = c << 49 | (data is not None) << 48 | addr << 32 | (data or 0)
            self.turn("cs_go")
            await self.until(lambda: self.get("n_ca") != old, 2000, f"no answer from register {addr:#x} of strip {c}", 4)
            return self.get("ca")

    async def side(self, c, how, addr, data=0, ns=100_000):
        """A register of the base die over the sideband: (status, data)."""
        async with self.side_lock[c]:
            if how & WRITE:
                await self.reg(c, LOW, data & 0xFFFFFFFF)
                if how & WIDE:
                    await self.reg(c, HIGH, data >> 32)
            await self.reg(c, GO, how | addr)
            t0 = now()
            while True:
                await Timer(100, "ns")
                s = await self.reg(c, STAT)
                if not s >> 5 & 1:
                    break
                assert now() - t0 < ns, f"channel {c}: the access to {addr:#x} of the base die does not end"
            low = await self.reg(c, LOW)
            return s >> 8 & 7, low | (await self.reg(c, HIGH)) << 32 if how & WIDE else low

    async def rd(self, c, addr, mmio=1):
        s, v = await self.side(c, MMIO * mmio, addr)
        assert s == 0, f"channel {c}: reading register {addr:#x} of the base die: status {s}"
        return v

    async def wr(self, c, addr, data, mmio=1):
        s, _ = await self.side(c, WRITE | MMIO * mmio, addr, data)
        assert s == 0, f"channel {c}: writing register {addr:#x} of the base die: status {s}"

    async def counters(self, c):
        return {n: await self.reg(c, CNT + 4 * k) for k, n in enumerate(COUNTERS)}

    # ------------------------------------------------------------ power
    async def begin(self, **wires):
        """Everything off, all inputs at their default. `wires`: settings of the PHYs and of the core dies."""
        d, rng = self.dut, self.rng
        for name in ("por_n resetsb_n vdd_ok cs_go cs w_trdy_pm w_err w_sb_lose w_sb_err do_retrain do_linkerror bad_n bad_d f_rber f_shift_pm f_stall_pm f_pfail_pm f_full img_load wr_go "
                     "wr_pages load start cfg_nr cfg_first cfg_s32 cfg_hstop cfg_wstop cfg_rest cfg_layers cfg_tokens cfg_lines cfg_att cfg_due cfg_part").split():
            getattr(d, name).value = 0
        d.resetbd_n.value, d.tj.value = 1, 100                          # 50 C
        d.ref_half.value, d.half.value, d.jitter.value = rng.choice([2500, 3123, 5000]), 500, 40
        for c in self.all:
            self.put("phase", rng.randrange(1000), c)
        d.w_lat.value, d.w_sb_lat.value = 8, 120
        d.f_tr.value, d.f_tprog.value, d.f_ters.value = 300, 500, 1000
        for name, value in wires.items():
            getattr(d, name).value = value
        d.rst_n.value = 1
        await Timer(3, "ns")
        d.rst_n.value = 0

    async def base_on(self):
        """Supplies and pins of the base die up to a living sideband."""
        d = self.dut
        d.por_n.value = 1
        await Timer(300, "ns")
        d.resetsb_n.value = 1
        await self.until(lambda: self.get("phy_sb_rst_n"), 3000, "sideband of the base die out of reset")
        d.vdd_ok.value = 1
        await Timer(500, "ns")

    async def cold_start(self, npu_first=None):
        """From no supply on either die to channels that take commands. The two dies do not wait for each other."""
        d, rng = self.dut, self.rng
        npu_first = rng.random() < 0.5 if npu_first is None else npu_first
        await Timer(50, "ns")
        if npu_first:
            d.rst_n.value = 1
            await Timer(rng.randrange(3000), "ns")
        await self.base_on()
        d.rst_n.value = 1
        await Timer(100, "ns")
        await self.wr(0, VOLT_OK, 1, mmio=0)                            # the word of the host that the supplies are there
        d.resetbd_n.value = 0
        await Timer(1, "us")
        d.resetbd_n.value = 1
        t0 = now()
        await self.every(self.link_up)
        t1 = now()
        await self.until(lambda: self.get("ready_pin"), 2_000_000, "READY of the base die", 200)
        self.log(f"both links up {t1 - t0:.0f} ns after RESETBD_n, READY {now() - t0:.0f} ns; compute die {'first' if npu_first else 'later'}")
        await self.every(self.open_channel)

    async def link_up(self, c, ns=100_000):
        t0, s = now(), 0
        while s & (READY | DOWN | ERROR) != READY:
            assert now() - t0 < ns, f"the link of channel {c} does not come up: STAT {s:#x}, CTL {await self.reg(c, CTL):#x}, PHY {self.get('phy_state', c):#x}, " \
                f"adapter of the base die {[hex(await self.rd(c, LINK + 4 * k, mmio=0)) for k in range(8)]}"
            await Timer(200, "ns")
            s = await self.reg(c, STAT)
        return now() - t0

    async def open_channel(self, c, retry_host=0):
        """What the firmware does with a channel after READY (tb/hbf_client/host.py), as far as registers go."""
        assert await self.rd(c, BUCSTS) & 3 == 1, "the channel is not ready"
        assert await self.rd(c, VID) >> 16 == 0x4246, "not this product"
        size = 4 * await self.rd(c, FIOSZ)
        assert size == PAGES, f"the channel has {size} pages, the bench thinks {PAGES}"
        units = await self.rd(c, MAXDLU)
        await self.wr(c, RDCFG, 5 << 8 | 3 << 4 | retry_host)
        await self.wr(c, BLKCFG, 2 << 4 | 1)
        await self.wr(c, WRCFG, 128 << 16 | 128 << 8 | units)
        await self.wr(c, ISTAT, 0x7FFF)
        await self.wr(c, IMASK, CAUSES)
        await self.wr(c, BUCC, await self.rd(c, BUCC) & ~0xC1 | 1 << 6 | 1)

    # ------------------------------------------------------------ after a lost link
    async def new_link(self, c, kind=1):
        """The way of docs/notes/notes_hbf_die.md: BUCR over the sideband (1: adapter and link; None: the host has written one already), wait until the own
        link has left Active, reset the own adapter, link and PHY, bring them up again, open the channel. Returns ns and the cause that the base die gives."""
        t0 = now()
        if kind is not None:
            await self.wr(c, BUCR, RESET_KEY | kind)
        while await self.reg(c, STAT) & READY:
            assert now() - t0 < 50_000, f"channel {c}: the link stays although the base die has reset its end"
            await Timer(100, "ns")
        await self.reg(c, CTL, 0x100)
        await Timer(100, "ns")
        await self.reg(c, CTL, 0x103)
        await self.link_up(c)
        await self.ready_again(c)
        s = await self.reg(c, STAT)
        assert s & (READY | DOWN | ERROR) == READY, f"channel {c}: the link has come and gone again: STAT {s:#x}"
        return now() - t0, await self.rd(c, CAUSE, mmio=0)

    async def quiet(self, ns=30_000):
        """Clears the causes of the interrupt in all channels of the base die until the news of it has come back over the sideband. Returns what they were."""
        async def one(c):
            t0, was = now(), 0
            while True:
                here = await self.rd(c, ISTAT)
                await self.wr(c, ISTAT, here)
                was |= here
                if not await self.reg(c, STAT) & FROM_BASE:
                    return was
                assert now() - t0 < ns, f"channel {c}: the interrupt of the base die stays although its causes are cleared"
        was = await self.every(one)
        await Timer(20, "ns")
        return was

    async def ready_again(self, c, ns=1_000_000):
        t0 = now()
        while await self.rd(c, BUCSTS) & 3 != 1:
            assert now() - t0 < ns, f"channel {c} does not become ready: BUCSTS {await self.rd(c, BUCSTS):#x}, STAT {await self.rd(c, STATUS):#x}"
            await Timer(500, "ns")
        await self.open_channel(c)

    async def new_engine(self, warned=True):
        """Reset of the whole compute die of the bench: the strips have one reset, and the chains of the engine run through all of them. `warned`: the base
        die ends its links first; if not it sees a partner that is gone, and wants to be told over the sideband afterwards."""
        d, t0 = self.dut, now()
        if warned:
            await self.every(lambda c: self.wr(c, BUCR, RESET_KEY | 1))
        d.cfg_layers.value, d.rst_n.value = 0, 0
        await Timer(self.rng.randrange(200, 2000), "ns")
        d.rst_n.value = 1
        await Timer(100, "ns")
        if not warned:
            await Timer(2000, "ns")                                     # the base die has to notice it
            await self.every(lambda c: self.wr(c, BUCR, RESET_KEY | 1))
            await self.every(lambda c: self.reg(c, CTL, 0x100))
            await Timer(100, "ns")
            await self.every(lambda c: self.reg(c, CTL, 0x103))
        await self.every(self.link_up)
        await self.every(self.ready_again)
        self.rewind()
        return now() - t0

    # ------------------------------------------------------------ the experts
    def network(self, r, shape, layers=3, tokens=16, k=3, experts=8, nf=6, nr=0, first=1, live=(1, 3), back=(1, 1), lead=1, ring=2.0, att=300, bias=None, wide=False,
                hrate=205, hlat=100):
        """A small mixture of experts and the settings of the engine for it, before the compute die leaves its reset. See test_engine.run."""
        d = self.dut
        self.shape, self.tokens, self.nf, self.n_layers = shape, tokens, nf, layers
        self.net = net = Net(r, shape, layers, experts, nf, nr, first, tokens, k, bias, wide)
        self.first_h = net.h.copy()
        words = sum(shape.beats)
        assert ring * words <= 1 << HA_W and self.pages() <= PAGES, "the experts do not fit"
        cfg = dict(cfg_nf=nf, cfg_nr=nr, cfg_first=first, cfg_ktop=k - 1, cfg_s32=shape.per == 32, cfg_grps=pack(shape.grps, 6), cfg_units=pack(shape.units, 7),
                   cfg_pad=pack(shape.pad, 6), cfg_pages=pack(shape.pages, 16), cfg_exp_i=net.exp_i & 63, cfg_exp_o=net.exp_o & 63, cfg_exp_d=net.exp_d & 63,
                   cfg_ring=int(ring * words), cfg_rwords=words, cfg_rdown=shape.beats[0], cfg_hrate=hrate, cfg_hlat=hlat, cfg_seed=int(r.integers(1, 1 << 31)) | 1,
                   cfg_tokens=tokens, cfg_lines=shape.lines[0], cfg_att=att, **spaces(*shape.lines, live, back, lead))
        for name, value in cfg.items():
            getattr(d, name).value = int(value)
        for c in self.all:
            net.write_hbm(WORK / f"hbm{c}.hex", c, 1 << HA_W)
            lanes = np.concatenate([m4.to_pages(net.channel_part(la, e, part, c)) for la in range(layers) for e in range(nf) for part in range(2)], 1)
            beats = lanes.reshape(4, -1, 64, 64).transpose(1, 0, 2, 3).reshape(-1, 64)
            assert len(beats) == 64 * self.pages()
            (WORK / f"flash{c}.hex").write_text("\n".join(row[::-1].tobytes().hex() for row in beats) + "\n")
        (WORK / "flash.hex").write_text("@0\n0\n")                      # of the dead model inside tb_engine

    def pages(self):
        """Flash pages of a channel that hold experts."""
        return 4 * self.n_layers * self.nf * sum(self.shape.pages)

    async def load(self):
        """Pages 0 to n - 1 of every channel, through the write wires of the read lanes, the link and the base die."""
        d, n = self.dut, self.pages()
        self.turn("img_load")
        d.load.value = 1
        await Timer(20, "ns")
        d.load.value = 0
        d.wr_pages.value = n
        self.turn("wr_go")
        t0, last, t = now(), None, now()
        while any(self.get("w_ok", c) + self.get("w_bad", c) < n for c in self.all):
            await Timer(200, "ns")
            at = [self.get(x) for x in ("w_ok", "w_again", "w_bad")]
            if at != last:
                last, t = at, now()
            assert now() - t < 100_000, f"the writing stands still: {[(self.get('w_ok', c), self.get('w_again', c), self.get('w_bad', c)) for c in self.all]} of {n} pages"
        bad = {c: (self.get("w_bad", c), hex(self.get("w_first", c))) for c in self.all if self.get("w_bad", c)}
        assert not bad, f"pages refused, first {{page, resp, user}}: {bad}"
        self.log(f"{n} pages of 4 KiB per channel written in {(now() - t0) / 1000:.1f} us, {4096 * n / (now() - t0):.1f} GB/s per channel, "
                 f"sent again {[self.get('w_again', c) for c in self.all]}")

    def progress(self):
        return [self.get(n) for n in ("n_words", "n_hw", "n_hr", "n_live", "n_back", "n_sum", "n_done")]

    async def standstill(self, ns):
        """Until nothing has moved in the engine for that long."""
        last, t = None, now()
        while now() - t < ns:
            await Timer(200, "ns")
            at = self.progress()
            if at != last:
                last, t = at, now()

    async def layer(self, i, patience=30_000):
        """One layer: activations and choices in, all sums out, compared bit for bit with the definition."""
        d, net = self.dut, self.net
        codes, scales, picks, gates = net.inputs(i)
        eng.write_layer(codes, scales, picks, gates)
        want = net.sums(i, codes, scales, picks, gates)
        await eng.step(d, cfg_due=NCH * len(want), start=1)
        await eng.step(d, start=0)
        await Timer(10, "ns")
        last, t, t0 = None, now(), now()
        while not self.get("ready"):
            await Timer(200, "ns")
            at = self.progress()
            if at != last:
                last, t = at, now()
            if now() - t > patience:
                raise Stuck(f"layer {i} stands still: words from the lanes {[self.get('n_words', c) for c in self.all]} of {[64 * self.get('n_orders', c) for c in self.all]} "
                            f"ordered, {self.get('n_done')} of {NCH * len(want)} sums are out")
        got = eng.read_sums(self.shape)
        assert got.keys() == want.keys(), f"layer {i}: sums for {len(got)} tokens instead of {len(want)}"
        bad = {t: int((got[t] != want[t]).sum()) for t in want if (got[t] != want[t]).any()}
        if bad:
            t = next(iter(bad))
            j = int(np.flatnonzero(got[t] != want[t])[0])
            raise AssertionError(f"layer {i}: {sum(bad.values())} of {len(want) * self.shape.hid} sums wrong, tokens {list(bad)[:8]}; token {t}, output {j}: "
                                 f"{got[t][j]:08x} instead of {want[t][j]:08x}; words from the lanes that were wrong: {[self.get('n_wrong', c) for c in self.all]}")
        net.step(got)
        self.sums = getattr(self, "sums", 0) + len(want) * self.shape.hid
        return now() - t0

    def rewind(self):
        """The network as it was before its first layer; the engine has been reset."""
        self.net.h = self.first_h.copy()
        eng.seen = 0

    async def run(self, layers=None, patience=30_000):
        """All layers. What leaves the lanes is compared as well, word by word."""
        d, n = self.dut, layers or self.n_layers
        d.cfg_layers.value = n
        times = [await self.layer(i, patience) for i in range(n)]
        words = self.check_words(n)
        self.log(f"{n} layers of {self.nf} experts {self.shape.hid}/{self.shape.inter}: all {self.sums} sums right, {NCH * words} words from the lanes right; us per layer "
                 + ", ".join(f"{t / 1000:.1f}" for t in times))
        return times

    def check_words(self, n):
        """What has left the lanes in n layers since the reset."""
        words = 64 * 4 * n * self.nf * sum(self.shape.pages)
        assert [self.get("n_words", c) for c in self.all] == [words] * NCH and self.get("n_wrong") == 0, \
            f"words from the lanes {[self.get('n_words', c) for c in self.all]} of {words}, wrong {[self.get('n_wrong', c) for c in self.all]}, first {[hex(self.get('wrong', c)) for c in self.all]}"
        assert self.get("n_lost") == 0, f"lost pages: {[self.get('n_lost', c) for c in self.all]}"
        assert self.get("slips") == 0, "the clocks of the two dies run apart"
        return words


def small(**kw):
    """A shape and a load that takes little time: 20 pages per expert and channel."""
    return dict(shape=Shape(NCH, 256, 256), **kw)
