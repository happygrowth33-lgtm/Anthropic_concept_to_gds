"""The host of one channel, for the tests: power, registers, traffic, and the check of everything it got back."""
import os
import random
from collections import Counter
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, First, RisingEdge, Timer

import ref_top as ref
from ref_top import Log, Memory, Read, Unit, Write

P = dict(p.split("=") for p in os.environ["TOP_PARAMS"].split(",") if p)
PL_LG, BLK_LG, LB_W, SPARES = int(P.get("PL_LG", 4)), int(P.get("BLK_LG", 4)), int(P.get("LB_W", 2)), int(P.get("SPARES", 2))
STAGES = int(P.get("STAGES", 4))
BOOT_LIMIT = int(P.get("BOOT_LIMIT", 16_000_000))               # cycles that hbf_boot waits for an answer of the core dies, see run.py
NP, PAGES, NB = 1 << PL_LG, 1 << BLK_LG, 1 << LB_W              # planes, pages of a block, blocks of a plane
HOST_PAGES = 1 << PL_LG + BLK_LG + LB_W                         # pages that the host sees
WORK = Path(os.environ["WORK"])
A = dict(BUCCAP=0x00, BUCC=0x0C, BUCSTS=0x10, BUCR=0x14, TMON=0x18, TMR0=0x100, TMR1=0x104, AVGPEC=0x148, REDCAP=0x14C, TTTEMP=0x150,
         RDCFG=0x330, BLKCFG=0x334, RDLIM=0x338, WRCFG=0x33C, THCFG=0x340, THPER=0x344, THGAP=0x348, STAT=0x350, TEMP=0x354, COPY=0x358,
         JOB=0x35C, PECNOW=0x360, BLOCKS=0x364, SPARE=0x368, ISTAT=0x370, IMASK=0x374, LOGKIND=0x378, CTRL=0x37C, NERR=0x380,
         NLINK=0x384, NSNAP=0x388, NLOST=0x38C, TIME=0x390, JOBZ=0x394, SCRATCH=0x3F8)
DEFAULT = dict(cfg_tr=300, cfg_tr_blk=0, cfg_tr_wl=0, cfg_tprog=3000, cfg_ters=5000, cfg_rber=0, cfg_trst_up=200, cfg_trst=200,
               cfg_shift_pm=0, cfg_shift_max=3, cfg_pfail_pm=0, cfg_nstall_pm=0, cfg_fbad_pm=0, cfg_new=1, cfg_mute=0, cfg_deaf=0,
               bk_valid=0, bk_op=0, bk_page=0, bk_beat=0, bk_data=0, go_r=0, go_w=0, cfg_r_cmds=0, cfg_w_free=0, cfg_w_units=64,
               cfg_w_cmds=128, cfg_w_turn=24, cfg_rstall_pm=0, cfg_bstall_pm=0, cfg_rhold=0,
               cfg_rate=0, log_flush=0, sb_go=0, sb_we=0, sb_mmio=1, sb_addr=0, sb_wdata=0, tj=50, flush=0, lk_event_valid=0, lk_event_code=0,
               lk_stat=0)


def size(name):
    f = WORK / name
    return f.stat().st_size if f.exists() else 0


class Host:
    since = 0                                                   # lines of the log of the core dies that belong to the start
    on = 0                                                      # when they got their power: the time in their log starts there

    def __init__(self, dut, **cfg):
        self.d, self.cfg = dut, {**DEFAULT, **cfg}
        self.rng = random.Random(cocotb.RANDOM_SEED)
        self.mem = Memory(PL_LG, BLK_LG, LB_W)
        self.units, self.stat, self.soft = [], Counter(), ()
        self.infos = Counter()                                  # (status, info) of all beats
        self.dies, self.phys = [], {}                           # log of the core dies; (block, plane) of the host -> physical block
        self.torn = []                                          # writes without an answer because of a cut
        self.count = 0                                          # pages handed to the players
        self.closed = []                                        # [from, to, status]: times in which the door is or may be shut

    # ------------------------------------------------------------ power, reset, registers
    async def power_up(self, wait=True):
        d = self.d
        for k, v in self.cfg.items():
            getattr(d, k).value = v
        d.rst_n.value = 1
        d.pwr_n.value = 1
        await Timer(1, "ns")
        d.pwr_n.value = 0
        await Timer(1, "ns")
        cocotb.start_soon(Clock(d.clk, 1, "ns").start())
        await Timer(5, "ns")
        await self.flushed()
        self.log = Log(WORK / "top.log")
        self.log.at, self.nand_at = size("top.log"), size("nand.log")
        await ClockCycles(d.clk, 3)
        await self.power_on(wait=False)
        if wait:
            await self.ready()
            await self.flushed()
            self.dies += self.nand()
            self.since = len(self.dies)
        return self

    async def power_off(self, cycles=20):
        self.d.pwr_n.value = 0
        await ClockCycles(self.d.clk, cycles)

    async def power_on(self, wait=True):
        self.d.pwr_n.value = 1
        self.on = self.now()
        if wait:
            await self.ready()

    async def reset(self, cycles=20, wait=True):
        self.d.rst_n.value = 0
        await ClockCycles(self.d.clk, cycles)
        self.d.rst_n.value = 1
        if wait:
            await self.ready()

    async def ready(self, limit=3_000_000):
        await self.until(self.d.run, 1, limit, "the channel does not start")

    async def until(self, sig, level, limit, what):
        """Wait for the level of a signal of one bit."""
        await RisingEdge(self.d.clk)
        if int(sig.value) == level:
            return
        end = Timer(limit, "ns")
        got = await First(RisingEdge(sig) if level else FallingEdge(sig), end)
        assert got is not end, f"{what}: {self.now()} ns, shst {int(self.d.shst.value)}, fatal {int(self.d.fatal.value)}"
        await RisingEdge(self.d.clk)

    def now(self):
        return int(self.d.now.value)

    async def cycles(self, n):
        await ClockCycles(self.d.clk, max(n, 1))

    async def set(self, **kw):
        for k, v in kw.items():
            getattr(self.d, k).value = v
        await RisingEdge(self.d.clk)

    async def access(self, addr, data=None, mmio=1, ok=True):
        """One register access over the sideband."""
        d = self.d
        d.sb_we.value, d.sb_mmio.value, d.sb_addr.value, d.sb_wdata.value = data is not None, mmio, addr, data or 0
        d.sb_go.value = 1
        await ClockCycles(d.clk, 2)
        d.sb_go.value = 0
        await self.until(d.sb_done, 1, 200_000, f"no answer to the access to register {addr:x}")
        if ok:
            assert not int(d.sb_bad.value), f"register {addr:x} refuses"
        return int(d.sb_q.value)

    async def rd(self, name):
        return await self.access(A[name])

    async def wr(self, name, data):
        await self.access(A[name], data)

    async def enable(self, on=1, wls=1):
        v = await self.rd("BUCC")
        await self.wr("BUCC", v & ~0xC1 | wls << 6 | on)

    async def stop(self):
        """The orderly stop: EN 1 -> 0, then wait until everything is saved."""
        t = self.now()
        await self.enable(0)
        self.closed.append([t, ref.FAR, ref.BUSY])
        for _ in range(4000):
            if int(self.d.shst.value) == 2:
                return
            await self.cycles(500)
        raise AssertionError(f"the stop does not end: shst {int(self.d.shst.value)}, idle {int(self.d.idles.value):07b}")

    async def tables_saved(self, n=2):
        """After a start the tables are copied twice, beside the traffic, on planes that hbf_boot borrows for a page at a
        time. Wait for the end of it, for tests that need every plane."""
        for _ in range(4000):
            if await self.rd("COPY") >= n:
                return
            await self.cycles(500)
        raise AssertionError(f"copy {await self.rd('COPY')} of the tables, {n} expected")

    def opened(self):
        """From now on commands are taken again."""
        for w in self.closed:
            w[1] = min(w[1], self.now())

    # ------------------------------------------------------------ traffic
    def data(self):
        return [f"{self.rng.getrandbits(512):0128x}" for _ in range(64)]

    def unit(self, page, port=None, style="burst", data=None, ids=None, gap=0, want=None, parts=None, user=0):
        """A page to be written: style burst (one command), single (64 of 64 bytes), mixed (pieces of any size, in any
        order), or `parts` = [(first beat, beats)]. port: a number, None = any, or several for the pieces. Returns its commands."""
        rng = self.rng
        u = Unit(page, data or self.data(), want)
        ports = port if isinstance(port, (tuple, list)) else (rng.randrange(4) if port is None else port,)
        if parts:
            pass
        elif style == "burst":
            parts = [(0, 64)]
        elif style == "single":
            parts = [(k, 1) for k in range(64)]
        elif style == "shuffled":
            parts = [(k, 1) for k in range(64)]
            rng.shuffle(parts)
        else:
            parts, k = [], 0
            while k < 64:
                n = min(64 - k, rng.choice((1, 1, 2, 3, 4, 7, 8, 16, 32)))
                parts.append((k, n))
                k += n
            rng.shuffle(parts)
        for k, n in parts:
            u.cmds.append(Write(rng.choice(ports), rng.randrange(0x3000) if ids is None else ids, page << 12 | k << 6, (u.data * 2)[k:k+n],
                                user, gap, unit=u))
        self.units.append(u)
        return list(u.cmds)

    async def play(self, reads=(), writes=(), wait=True, limit=1_000_000):
        """Hand commands to the players: each list in the order of its port."""
        d = self.d
        await self.flushed()                                    # a reset or a lost link in the log ends only what was sent before it
        self.log.step()
        if reads:
            for p in range(4):
                (WORK / f"rd{p}.txt").write_text("".join(f"{c.gap} {c.id} {c.addr:x} {c.len} {c.user}\n" for c in reads if c.p == p))
            d.go_r.value = 1
        if writes:
            n = Counter(c.unit for c in writes if c.unit)
            for u in n:
                if u.number is None:
                    u.number, self.count = self.count, self.count + 1
            for p in range(4):
                mine = [c for c in writes if c.p == p]
                (WORK / f"wr{p}.txt").write_text("".join(f"{c.gap} {c.id} {c.addr:x} {c.len} {c.user} "
                                                         f"{c.unit.number if c.unit else -1} {n[c.unit]}\n" for c in mine))
                (WORK / f"wd{p}.txt").write_text("".join(f"{c.gaps[k] if c.gaps else 0} {int(k == c.len)} {x}\n"
                                                         for c in mine for k, x in enumerate(c.data)))
            d.go_w.value = 1
        self.log.sent(reads, writes)
        await ClockCycles(d.clk, 3)
        d.go_r.value = 0
        d.go_w.value = 0
        await ClockCycles(d.clk, 2)
        if wait:
            await self.finished(limit)

    async def finished(self, limit=1_000_000, reads=True, writes=True):
        if reads:
            await self.until(self.d.busy_r, 0, limit, "a read is not answered")
        if writes:
            await self.until(self.d.busy_w, 0, limit, "a write is not answered")

    async def flushed(self):
        """Everything that has happened is in the log files now."""
        self.d.log_flush.value = 0
        await Timer(3, "ns")
        self.d.log_flush.value = 1
        await Timer(3, "ns")
        self.d.log_flush.value = 0

    # ADMIN commands over the main band, one at a time: op = AxADDR[7:0], arg = AxADDR[35:8]
    async def admin_w(self, op, arg=0, data=0, port=0, id=0x3FFF, user=2):
        c = Write(port, id, arg << 8 | op, [f"{data:0128x}"], user)
        await self.play(writes=[c], wait=False)
        await self.finished(reads=False)
        await self.flushed()
        self.log.step()
        return c.status, c.info

    async def admin_r(self, op, arg=0, len=0, port=0, id=0x3FFF, user=2):
        c = Read(port, id, arg << 8 | op, len, user)
        await self.play(reads=[c], wait=False)
        await self.finished(writes=False)
        await self.flushed()
        self.log.step()
        return [(status, info, int(data, 16)) for _, _, _, info, status, data in c.beats]

    async def errors(self, log=1):
        """An error log (1 HBF, 2 UCIe), oldest entry first: (kind, code, info, stage, physical block, page)."""
        out = []
        for status, info, data in await self.admin_r(0x04, log, 15 if log == 1 else 7):
            if status == 3:                                     # empty
                return []
            assert status == 0, f"error log: {status:x}/{info}"
            for k in range(4):
                n, _, w, p = (data >> 128 * k + 32 * i & 0xFFFFFFFF for i in range(4))
                if w >> 31:
                    out.append((n, (w >> 27 & 15, w >> 23 & 15, w >> 20 & 7, w >> 17 & 7, p >> 23 & 127, p & 0x7FFFFF)))
        return [e for _, e in sorted(out)]

    async def smart(self):
        """The smart log (ADMIN 0x04, page 0, two beats) by names; the places are those of `num` in hbf_log.sv."""
        got = await self.admin_r(0x04, len=1)
        assert [g[:2] for g in got] == [(0, 0)] * 2, got
        w = [g[2] >> 32 * i & 0xFFFFFFFF for g in got for i in range(16)]
        s = dict(zip(("corrected", "many", "retried", "lost", "erased", "units", "programs", "erases", "prog_failed", "erase_failed"), w[6:16]))
        s |= dict(run=w[0] & 1, en=w[0] >> 1 & 1, fatal=w[0] >> 2 & 1, starts=w[0] >> 16, us=w[3] << 32 | w[2], read=w[5] << 32 | w[4])
        s |= dict(blocks=w[16], pec_max=w[17] & 0xFFFF, spare=w[17] >> 16, average=w[18], cycles=w[19], entries=w[20], missed=w[23], copy=w[24])
        return s

    async def recover(self):
        """What a host does after a reset or the loss of the link: it sends every page once more that has not been
        answered, with the same data. 0x0: written now. 0x2: it had come through. 0x6 info 2: the block has to start again
        with page 0. Afterwards all of them are there."""
        torn, self.torn = sorted(self.torn, key=lambda u: (u.page >> PL_LG & PAGES - 1, u.t0)), []
        for u in torn:
            block, n = self.mem.split(u.page)
            have = {k: w for k, w in self.mem.block[block].now.items() if k < n}
            c = self.unit(u.page, port=u.page & 3, data=u.data, want={(0, 0), (2, 0), (6, 2)})
            c[0].unit.again = u
            await self.play(writes=c)
            await self.check()
            if (6, 2) in c[0].unit.status:
                for k in range(n + 1):
                    c = self.unit(self.mem.join(block, k), port=u.page & 3, data=have.get(k, u.data))
                    await self.play(writes=c)
                    await self.check()
        return len(torn)

    def mixed(self, units):
        """The commands of these units port by port, the pieces of two pages of a port mixed; a page begins after the one
        before it, and both are complete before a third one begins. More would be a trap: a port takes 128 commands, and
        a page whose last piece waits behind them holds up all later pages of its block until its time is over (0x5)."""
        out = []
        for p in range(4):
            queue = [q for q in ([c for c in u if c.p == p] for u in units) if q]
            while queue:
                a, b = queue.pop(0), queue.pop(0) if queue else []
                out.append(a.pop(0))
                while a or b:
                    out.append((a if a and (not b or self.rng.random() < 0.6) else b).pop(0))
        return out

    def spread(self, pages, n=None, style="burst", ports=(0, 1, 2, 3), ids=0x3000, order=None, gap=0):
        """Reads of whole pages or of single beats."""
        rng, out = self.rng, []
        for i, page in enumerate(pages):
            p = ports[i % len(ports)]
            if style == "burst":
                out.append(Read(p, rng.randrange(ids), page << 12, 63, gap=gap))
            elif style == "single":
                out += [Read(p, rng.randrange(ids), page << 12 | k << 6, 0, gap=gap) for k in range(64)]
            else:
                k = rng.randrange(64)
                out.append(Read(p, rng.randrange(ids), page << 12 | k << 6, rng.randrange(64 - k), gap=gap))
        return out

    # ------------------------------------------------------------ check
    async def check(self, expect=None, settle=True):
        """Go through everything since the last check: first the writes make the history, then the reads are compared.
        expect(unit) -> the only answer that is right; without it every answer but 0x0 is an error."""
        await self.flushed()
        log = self.log
        log.step()
        done, rest, torn = [], [], []
        cuts = [t for t, what in log.cuts if what in (0, 2, 4)]
        for u in self.units:
            u.settle()
            cut = next((t for t in cuts if u.t0 is None or t >= u.t0), None)
            if u.end is None and u.first_end is not None and cut:       # some of its answers got through
                u.end = cut
            if u.end is not None:
                done.append(u)
            elif cut is None:
                rest.append(u)
            elif u.t0 is not None:
                torn.append(u)
                u.end = cut
        self.units = rest
        log.cuts.clear()
        for u in done + torn:
            self.mem.open[u.page].append(u)
        for u in sorted(done, key=lambda u: u.t0):              # the order in which a block was sent
            want = u.want or (expect(u) if expect else (0, 0))
            assert u.status <= (want if isinstance(want, set) else {want}), \
                f"page {u.page:x}: answers {u.status}, expected {want}, {u.t0}..{u.end}"
            # if EN has changed between the pieces of a page every command has an answer of its own, and the page is not there
            status = min(u.status)[0]
            assert len(u.status) == 1 or status and max(u.status)[0] == ref.W_VENDOR, f"page {u.page:x}: different answers {u.status}"
            self.stat["write", status] += 1
            if status == 0:
                self.mem.written(u)
            elif status == ref.W_OVER and u.again:
                self.mem.there(u, u.again.t0, u.end)
            else:
                self.mem.refused(u, status)
        for u in sorted(torn, key=lambda u: u.t0):              # all that was answered came before the cut
            self.mem.torn(u)
        self.torn += torn
        self.follow(done)
        self.compare(log.reads)
        log.reads, log.writes = [c for c in log.reads if len(c.beats) != c.len + 1], []
        if settle:
            assert log.quiet(), "something is still under way"
        return self.stat

    def follow(self, done):
        """Which physical block has page 0 of a block of the host gone to?"""
        lines = self.nand()
        self.dies += lines
        went, units = {}, {}
        for l in lines:
            page = int(l[2])
            if l[0] == "P" and page >> PL_LG & PAGES - 1 == 0 and page >> PL_LG + BLK_LG < NB + SPARES:     # not the saved tables
                went.setdefault(page & NP - 1, []).append(page >> PL_LG + BLK_LG)
        for u in sorted((u for u in done if u.page >> PL_LG & PAGES - 1 == 0 and u.status & {(0, 0), (7, 0)}), key=lambda u: u.end):
            units.setdefault(u.page & NP - 1, []).append(u.page >> PL_LG + BLK_LG)
        for plane, blocks in units.items():
            if len(blocks) == len(went.get(plane, ())):
                self.phys.update({(b, plane): x for b, x in zip(blocks, went[plane])})

    def compare(self, reads):
        bad = []
        for c in reads:
            if len(c.beats) != c.len + 1 or c.user & 3 == 2 and c.want is None:
                continue
            page, first = c.addr >> 12, c.addr >> 6 & 63
            if c.some and not any((b[4], b[3]) == c.some for b in c.beats):
                bad.append(f"address {c.addr:x}: no beat with {c.some}, accepted at {c.t}")
            for k, (t, _, resp, info, status, data) in enumerate(c.beats):
                self.stat[status] += 1
                self.infos[status, info] += 1
                if c.want is not None:
                    if (status, info) != c.want and status != c.want or data != ref.ZERO:
                        bad.append(f"address {c.addr:x}: {status:x}/{info}, expected {c.want}, accepted at {c.t}")
                    continue
                if (status, info) == c.some and data == ref.ZERO and resp == 2:
                    continue
                shut = [w for w in self.closed if w[0] <= t and w[1] >= c.t]
                if any(status == w[2] for w in shut) and data == ref.ZERO:
                    continue
                if resp != (0 if status in (0, ref.CECC) else 2):       # with 0x5 the data are good
                    bad.append(f"RRESP {resp} with status {status:x}")
                text = self.mem.beat(c.p, page, first + k, c.t, t, info, status, data, self.soft)
                if text:
                    bad.append(text)
        assert not bad, f"{len(bad)} wrong beats: " + "\n".join(bad[:5])

    # ------------------------------------------------------------ core dies
    async def back(self, op, block, n, plane, data=0, beat=0):
        """Back door of the core dies, see nand_full.sv: physical block, page of the block, plane."""
        await self.set(bk_valid=1, bk_op=op, bk_page=block << PL_LG + BLK_LG | n << PL_LG | plane, bk_beat=beat, bk_data=data)
        await self.set(bk_valid=0)

    def together(self, since, kind="P", length=None):
        """How many planes programmed at the same time, at most, from line `since` of the log of the core dies on."""
        begun = [int(l[1]) for l in self.dies[since:] if l[0] == kind]
        length = length or self.cfg["cfg_tprog"]
        return max((sum(a <= t < a + length for a in begun) for t in begun), default=0)

    def nand(self, kinds="SPEXR"):
        """Lines of the log of the core dies since the last call."""
        with open(WORK / "nand.log") as f:
            f.seek(self.nand_at)
            text = f.read()
        text = text[:text.rfind("\n") + 1]
        self.nand_at += len(text)
        return [l.split() for l in text.splitlines() if l[0] in kinds]
