"""What the software and the pins around the HBF base die do in the tests of tb_die.sv.

Numbers of registers and of sections are those of OCP HBF v0.7.0.
"""
import os
import random

import cocotb
from cocotb.triggers import Lock, Timer

ST_ACTIVE, ST_ERROR, ST_RETRAIN = 1, 0xA, 0xB
SC_OK, SC_UR, SC_CA, SC_TIME = 0, 1, 4, 6
# always-on registers (5.9.1) and MMIO registers (5.9.2)
STS, VPR, VOLT_OK, DIE, RUNS, FATAL, STOPPED, KEPT, IN_RESET, CAUSE, LINK = 0x004, 0x200, 0x240, 0x244, 0x248, 0x24C, 0x250, 0x254, 0x258, 0x25C, 0x300
BUCC, BUCSTS, BUCR = 0x00C, 0x010, 0x014
RESET_KEY = 0x48424600          # BUCR[31:8]
LCLK = int(os.environ.get("LCLK", 1000))                                # MHz; 500 and 250 are speed grades 2 and 1 (table 4)
SLOW = 1000 / LCLK                                                      # cycles of the RDI are so much longer: limits of the bench, not of the die
SSG = {1000: 4, 500: 2, 250: 1}[LCLK]                                   # BUCC[23:16]
GRADE_RATE = {1000: 192, 500: 96, 250: 48}[LCLK]                        # GB/s per channel: 3.072 TB/s of 16, 1.536 of 16, 0.384 of 8
TMON, ISTAT = 0x018, 0x370
# Table 15 with the values of this design; what is not in here reads as 0. (offset: value, bits that can be written)
AON = {0x000: (0x0001_0000, 0), 0x004: (0x61, 0), 0x008: (1, 0), 0x010: (0, 0xFFFF_F000), 0x018: (0, 0xFFFF_FFFF), 0x01C: (0xFFFF_FFFF, 0),
       0x058: (0x402, 0),               # 32 GT/s, four AXI ports (l. 2764)
       0x098: (0x0007_00F0, 0),         # three kinds of BUCR, bursts of 64 bytes to 4 KiB (l. 2790)
       0x200: (0x0204_0005, 0), 0x204: (0x210, 0), 0x208: (0x220, 0),
       0x210: (0x0002_0500, 0), 0x214: (0x0001_0200, 0), 0x218: (0x0000_0705, 0), 0x21C: (0x0102_0000, 0), 0x220: (0x0005_0000, 0),     # 7.5
       0x240: (1, 0), 0x244: (None, 0), 0x248: (None, 0), 0x254: (None, 0), 0x25C: (0, 0)}
REG_CAP, REG_IRQ, REG_PLAY, REG_KEEP = 0x000, 0x310, 0x300, 0x304       # of channel_light only


def parity(x):
    return x.bit_count() & 1


def packet(op, addr=0, data=0, tag=0, be=None, ep=0, dst=4, src=1, space=0xF, bad_c=0, bad_d=0):
    """A sideband packet as 128 bits: figure 10 and table 14, layout as in the UCIe generator of UC Berkeley."""
    be = (0xFF if op & 8 else 0x0F) if be is None else be
    h = op | ep << 5 | be << 14 | tag << 22 | src << 29 | (space << 20 | addr) << 32 | dst << 56
    return h | (parity(h) ^ bad_c) << 62 | (parity(data) ^ bad_d) << 63 | data << 64


def unpack(p):
    """Fields of a packet that the base die has sent; its parities have to be right."""
    h, d = p & (1 << 64) - 1, p >> 64
    assert parity(h & (1 << 63) - 1) == 0, f"parity of the header {h:#x}"
    assert (h >> 63) == parity(d), f"parity of the data {d:#x}"
    return {"op": h & 31, "be": h >> 14 & 0xFF, "tag": h >> 22 & 31, "src": h >> 29 & 7, "addr": h >> 32 & 0xFFFFFF, "dst": h >> 56 & 7,
            "cr": h >> 61 & 1, "zero": h >> 5 & 0x1FF | h >> 27 & 3 | h >> 59 & 3, "data": d, "head": h}


class Interrupted(Exception):
    """Somebody has pulled a pin of the whole die while a test was busy with one channel."""


class Die:
    """Pins, supplies and the NPU ends of all channels."""

    def __init__(self, dut):
        self.dut = dut
        par = dict(p.split("=") for p in os.environ["DIE_PARAMS"].split(",") if p)
        self.n = int(par.get("NCH", 3))
        self.all = range(self.n)
        self.rng = random.Random(cocotb.RANDOM_SEED)
        self.mirror = {}
        self.epoch = 0                              # goes up when the whole die is reset
        self.tries = 1                              # accesses over the sideband: how often, if no completion comes
        self.late = 0                               # how often none came
        self.lock = Lock()
        self.reg_lock = [Lock() for _ in self.all]
        self.cmd_lock = [Lock() for _ in self.all]

    # ------------------------------------------------------------ signals with one field per channel
    def get(self, name, c):
        h = getattr(self.dut, name)
        w = len(h) // self.n
        return (int(h.value) >> (w * c)) & ((1 << w) - 1)

    def fields(self, name, c):
        """The same for a signal that has several numbers of 32 bits for every channel."""
        w = len(getattr(self.dut, name)) // self.n // 32
        return [self.get(name, c) >> 32 * i & 0xFFFFFFFF for i in range(w)]

    def one(self, name):
        return int(getattr(self.dut, name).value)

    def put(self, name, value, c=None):
        """One field, or the same value for all channels."""
        h = getattr(self.dut, name)
        w = len(h) // self.n
        old = self.mirror.get(name, 0)
        for i in self.all if c is None else [c]:
            old = old & ~(((1 << w) - 1) << (w * i)) | (value << (w * i))
        self.mirror[name] = old
        h.value = old

    def turn(self, name, c):
        self.put(name, (self.mirror.get(name, 0) >> c & 1) ^ 1, c)

    async def every(self, job, channels=None):
        """The same in several channels at once, all of them if none are named."""
        tasks = [cocotb.start_soon(job(c)) for c in (self.all if channels is None else channels)]
        return [await t for t in tasks]

    async def until(self, what, ns, why, step=100, sure=False):
        """Waits for a condition; returns how long it took. A reset of the whole die ends the wait, unless it is `sure` to end."""
        epoch = self.epoch
        for t in range(0, int(ns * SLOW) + 1, step):
            if what():
                return t
            if self.epoch != epoch and not sure:
                raise Interrupted
            await Timer(step, "ns")
        raise AssertionError(f"not within {ns} ns: {why() if callable(why) else why}")

    async def stays(self, what, ns, why, step=100):
        for _ in range(0, int(ns), step):
            assert what(), why
            await Timer(step, "ns")

    # ------------------------------------------------------------ begin: no supply, everything at its default
    async def start(self, skew=True):
        d, rng = self.dut, self.rng
        zero = ("por_n resetsb_n vdd_ok strap chipid tj h_sb_rst_n h_mb_rst_n h_adp_rst_n h_link_rst_n h_adp_on tr_on tr_wr_pm tr_gap_pm tr_stall_pm "
                "tr_units tr_ports gap_clr dc_go dc_port dc_we dc_addr dc_user dc_wdata sr_go sr_we sr_mmio sr_wide sr_addr sr_wdata cfg_trdy_pm cfg_err "
                "cfg_sb_lose cfg_sb_err cfg_drop_irq do_retrain do_linkerror inj_go bad_n bad_d inj_d inj_n log_ch log_i c_irq c_hang c_silent c_broken c_unit")
        for name in zero.split():
            getattr(d, name).value = 0
        d.resetbd_n.value = 1                       # figure 31: high from the beginning
        d.tj.value = 100                            # 50 C
        d.tr_mo.value, d.tr_len.value = 16, 64
        d.cfg_lat.value, d.cfg_sb_lat.value = 8, round(120 / SLOW)      # the sideband has a clock of its own, always 800 MHz
        d.c_rate.value, d.c_prog.value, d.c_lat.value = 2000, 400, 300
        self.put("c_boot", 200)
        # Reference clock 100 to 200 MHz, a clock of its own for each channel. Next to a slow one the reference clock is the fastest:
        # then the die has the fewest cycles of the channel for what it counts in cycles of the reference clock.
        d.ref_half.value = 2500 if LCLK < 1000 else rng.choice([2500, 3123, 5000]) if skew else 5000
        for c in self.all:
            self.put("l_half", round((rng.randint(490, 510) if skew else 500) * SLOW), c)
        await Timer(100, "ns")

    async def pins_up(self):
        """Always-on supply, then RESETSB_n: afterwards the sideband works."""
        d = self.dut
        d.por_n.value = 1
        await Timer(300, "ns")
        d.h_sb_rst_n.value = 1
        d.resetsb_n.value = 1
        await self.until(lambda: self.one("phy_sb_rst_n"), 3000, "sideband out of reset")

    async def volts_up(self, tell=True):
        """The other supplies, and the word of the host that they are there (through channel 0)."""
        self.dut.vdd_ok.value = 1
        await Timer(500, "ns")
        if tell:
            assert (await self.wr(0, VOLT_OK, 1))[0] == SC_OK

    async def pulse_bd(self, ns=1000):
        self.dut.resetbd_n.value = 0
        await Timer(ns, "ns")
        self.dut.resetbd_n.value = 1

    async def host_up(self, c, link=True):
        """Lets the NPU side of a channel out of reset in the order that hbf_rst uses, too."""
        self.put("h_adp_rst_n", 1, c)
        if link:
            self.put("h_link_rst_n", 1, c)
        await Timer(50, "ns")
        self.put("h_adp_on", 1, c)
        await Timer(50, "ns")
        self.put("h_mb_rst_n", 1, c)

    async def host_down(self, c, link=True):
        self.put("h_adp_on", 0, c)
        await Timer(50, "ns")
        self.put("h_mb_rst_n", 0, c)
        self.put("h_adp_rst_n", 0, c)
        if link:
            self.put("h_link_rst_n", 0, c)
        await Timer(100, "ns")

    async def link_up(self, c, ns=60_000):
        return await self.until(lambda: self.get("h_ready", c) and not self.get("h_down", c) and self.get("h_state", c) == ST_ACTIVE, ns,
                                lambda: f"link of channel {c}: " + ", ".join(f"{n} {self.get(n, c):x}" for n in (
                                    "h_state", "h_ready", "h_down", "h_error", "h_cause", "phy_state", "phy_mb_rst_n", "h_mb_rst_n")))

    async def enable(self, c):
        sc, v = await self.rd(c, BUCC, mmio=1)
        assert sc == SC_OK and (await self.wr(c, BUCC, v & ~0xFF0000 | SSG << 16 | 1, mmio=1))[0] == SC_OK
        await self.until(lambda: self.get("s_run", c) and self.get("s_en", c), 60_000, f"channel {c} runs")

    async def power_up(self, wait_ready=True):
        """All of 7.4 in one go; afterwards every channel takes commands."""
        await self.start()
        await self.pins_up()
        await self.volts_up()
        await self.pulse_bd()
        for c in self.all:
            await self.host_up(c)
        for c in self.all:
            await self.link_up(c)
        if wait_ready:
            await self.until(lambda: self.one("ready"), 60_000, "READY")
            for c in self.all:
                await self.enable(c)

    # ------------------------------------------------------------ registers over the sideband
    async def reg(self, c, we, addr, data=0, mmio=0, wide=0, ns=100_000):
        d = self.dut
        async with self.reg_lock[c]:
            for _ in range(self.tries):
                async with self.lock:
                    old = self.get("sp_n", c)
                    d.sr_we.value, d.sr_mmio.value, d.sr_wide.value, d.sr_addr.value, d.sr_wdata.value = we, mmio, wide, addr, data
                    self.turn("sr_go", c)
                    await Timer(10, "ns")
                await self.until(lambda: self.get("sp_n", c) != old, ns, f"completion of an access to {addr:#x} in channel {c}", 20, True)
                if self.get("sp_status", c) != SC_TIME:
                    break
                self.late += 1
            return self.get("sp_status", c), self.get("sp_data", c)

    async def rd(self, c, addr, mmio=0, wide=0):
        return await self.reg(c, 0, addr, 0, mmio, wide)

    async def wr(self, c, addr, data, mmio=0, wide=0):
        return await self.reg(c, 1, addr, data, mmio, wide)

    async def aon(self, addr, c=0):
        sc, v = await self.rd(c, addr)
        assert sc == SC_OK, f"always-on register {addr:#x}: status {sc}"
        return v

    # ------------------------------------------------------------ raw packets of the sideband
    async def inject(self, c, p, words=0):
        """`words` of 32 bits on the wire; 0: as many as its opcode says."""
        async with self.lock:
            self.dut.inj_d.value, self.dut.inj_n.value = p, words
            self.turn("inj_go", c)
            await Timer(round(3 * SLOW), "ns")

    async def seen(self, c, i):
        """Packet number i that the base die has sent, without the messages of the adapter and without interrupts."""
        async with self.lock:
            self.dut.log_ch.value, self.dut.log_i.value = c, i % 64
            await Timer(1, "ns")
            return self.one("log_q")

    # ------------------------------------------------------------ single commands over the main band
    async def cmd(self, c, we, addr, user=0, data=0, port=None, ns=60_000, bits=64):
        """Status and data, or (None, None) if the link was lost before the answer."""
        d = self.dut
        async with self.cmd_lock[c]:
            async with self.lock:
                old, lost = self.get("dr_n", c), self.get("dr_lost", c)
                d.dc_port.value = self.rng.randrange(4) if port is None else port
                d.dc_we.value, d.dc_addr.value, d.dc_user.value, d.dc_wdata.value = we, addr, user, data
                self.turn("dc_go", c)
                await Timer(10, "ns")
            await self.until(lambda: self.get("dr_n", c) != old or self.get("dr_lost", c) != lost, ns, f"answer of channel {c}", 20, True)
            if self.get("dr_n", c) == old:
                return None, None
            return self.get("dr_status", c), self.get("dr_data", c) & (1 << bits) - 1

    async def main_reg(self, c, we, addr, data=0, mmio=1, port=None):
        """ADMIN command 0x20 (5.9): register number in AxADDR[31:8], AxUSER[1:0] = 10, AxUSER[2] = MMIO."""
        st, v = await self.cmd(c, we, addr << 8 | 0x20, 0b010 | mmio << 2, data, port)
        return st, None if v is None else v & 0xFFFFFFFF

    # ------------------------------------------------------------ traffic
    def traffic(self, on, c=None):
        self.put("tr_on", int(on), c)

    async def drain(self, c, ns=100_000):
        """The host ends its commands, as 7.3 wants it before a reset."""
        self.traffic(0, c)
        await Timer(20, "ns")
        await self.until(lambda: self.get("n_open", c) == 0, ns, f"commands of channel {c} end")

    async def works(self, c, count=20, ns=200_000):
        """Traffic runs and is answered with success."""
        r, w = self.get("n_rd", c), self.get("n_wr", c)
        self.traffic(1, c)
        await self.until(lambda: self.get("n_rd", c) + self.get("n_wr", c) >= r + w + count, ns, f"channel {c} answers {count} commands")

    # ------------------------------------------------------------ BUCR (5.9.2.5) with the NPU's part of it
    async def bucr(self, c, kind, main=False, recover=True):
        if main:
            st, _ = await self.main_reg(c, 1, BUCR, RESET_KEY | kind)
            assert st == 0, f"the answer to BUCR type {kind} over the main band did not come: {st}"
        else:
            sc, _ = await self.wr(c, BUCR, RESET_KEY | kind, mmio=1)
            assert sc == SC_OK, f"BUCR over the sideband: status {sc}"
        if recover:
            await self.follow(c, kind != 0)

    async def follow(self, c, link, ns=50_000):
        """What the NPU has to do after the answer to a BUCR. Its own link layer is held by the keeper at once. The own PHY and
        adapter are reset only when the base die has gone: the other way round the base die would see its link break down
        while its link layer still listens, and after that type 00 does not help any more."""
        self.put("h_adp_on", 0, c)
        await self.until(lambda: self.get("h_state", c) != ST_ACTIVE, ns, f"channel {c} of the base die goes down", 20)
        await self.host_down(c, link)
        await self.host_up(c, link)
        await self.link_up(c)

    async def recover(self, c):
        """After a LinkError: BUCR type 01 over the sideband, and the own side with it."""
        await self.bucr(c, 1)

    async def restart(self, channels=None):
        """The NPU sides after RESETBD_n or RESETSB_n, until the channels take commands again."""
        for c in self.all if channels is None else channels:
            await self.host_down(c)
            await self.host_up(c)
        for c in self.all if channels is None else channels:
            await self.link_up(c)
            await self.until(lambda: self.get("s_run", c), 100_000, f"channel {c} runs")
            await self.enable(c)

    def event(self, c, code):
        """How often the channel was told of a link event (codes in hbf_base_die_ch) since its last reset."""
        return self.get("s_events", c) >> 16 * code & 0xFFFF

    def quiet_check(self):
        """At the end of every test: nothing went wrong inside the bench."""
        for c in self.all:
            assert self.get("s_wrong", c) == 0, f"channel {c}: rules broken"
            assert self.get("s_chan", c) == c, f"channel {c} is wired to the pins of channel {self.get('s_chan', c)}"
