"""Functional tests of the read path of the HBF base die against the model in ref.py."""
import os
import random
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer, with_timeout

import ref
from ref import CECC, DEAD, ERASED, FIELD, OK, PENDW, RETRY, UECC, ADDR

P = dict(p.split("=") for p in os.environ["HBF_PARAMS"].split(",") if p)
PL_LG, BLK_LG, TDL = int(P.get("PL_LG", 7)), int(P.get("BLK_LG", 10)), int(P.get("TDL", 8))
LST_LG = int(P.get("LST_LG", PL_LG - 1))
LAY = int(P.get("LAY", 1))                       # registers of the layout in hbf_rd_core
UE_RET = int(P.get("UE_RET", 1 - LAY))           # without it no read gives a block up (hbf_blk since 07:15): no 0x8
NP, ROWS = 1 << PL_LG, 1 << 23 - PL_LG
WORK = Path(os.environ["WORK"])
NO_PAGE = 0xFFFFFF

DEFAULT = dict(cfg_retry_host=1, cfg_max_lvl=3, cfg_cecc_thr=7, cfg_batch_wait=0, cfg_thr_gap=0, thr_severe=0,
               cfg_tr=600, cfg_tr_blk=0, cfg_tr_wl=0, cfg_tprog=3000, cfg_ters=5000, cfg_rber=0, cfg_shift_pm=0,
               cfg_pfail_pm=0, cfg_nstall_pm=0, cfg_shift_max=3, cfg_bad_page=NO_PAGE, cfg_rstall_pm=0, cfg_rhold=0,
               cfg_retired_pm=0, cfg_over_pm=0, cfg_pend_pm=0, cfg_blank_pm=0, cfg_there_pm=0, cfg_pend_end=0, cfg_dead=0,
               go=0, flush=0, inv_valid=0, inv_page=0, inv_block=0, wr_busy=0, wa_valid=0, wa_op=0, wa_plane=0, wa_row=0,
               ni_valid=0, ni_beat=0, ni_data=0)


def size(name):
    f = WORK / name
    return f.stat().st_size if f.exists() else 0


class Bench:
    def __init__(self, dut, **cfg):
        self.d, self.cfg = dut, {**DEFAULT, **cfg}
        self.rng = random.Random(cocotb.RANDOM_SEED)

    async def start(self):
        for k, v in self.cfg.items():
            getattr(self.d, k).value = v
        cocotb.start_soon(Clock(self.d.clk, 1, "ns").start())
        await self.reset()
        return self

    async def reset(self):
        d = self.d
        d.rst_n.value = 0
        await Timer(5, "ns")
        await self.flushed()
        self.start_at = (size("rd.log"), size("nand.log"))
        await RisingEdge(d.clk)
        d.rst_n.value = 1
        await RisingEdge(d.clk)

    async def set(self, **kw):
        for k, v in kw.items():
            if k in self.cfg:
                self.cfg[k] = v
            getattr(self.d, k).value = v
        await RisingEdge(self.d.clk)

    async def cycles(self, n):
        await Timer(n, "ns")
        await RisingEdge(self.d.clk)

    async def flushed(self):
        self.d.flush.value = 1
        await RisingEdge(self.d.clk)
        await RisingEdge(self.d.clk)
        await RisingEdge(self.d.clk)
        self.d.flush.value = 0
        await RisingEdge(self.d.clk)

    async def begin(self, cmds):
        """cmds: (port, wait before it, id, address, len, user)"""
        files = [[] for _ in range(4)]
        for p, dly, i, addr, ln, user in cmds:
            files[p].append(f"{dly} {i} {addr:x} {ln} {user}\n")
        for p in range(4):
            (WORK / f"cmd{p}.txt").write_text("".join(files[p]))
        self.d.go.value = 1
        await RisingEdge(self.d.clk)
        self.d.go.value = 0
        await RisingEdge(self.d.clk)
        await RisingEdge(self.d.clk)

    async def end(self, limit_us=100):
        if not int(self.d.done.value):
            await with_timeout(RisingEdge(self.d.done), limit_us, "us")
        await self.flushed()

    async def play(self, cmds, limit_us=100):
        await self.begin(cmds)
        await self.end(limit_us)

    def log(self):
        return ref.Log(WORK, self.start_at)

    def check(self, **kw):
        c = ref.Check(self.log(), PL_LG, BLK_LG, self.cfg, **kw)
        self.d._log.info("checked %d commands: %s", len(c.log.cmds), dict(c.stat))
        return c


def adr(page, beat=0):
    return page << 12 | beat << 6


def page_of(plane, row):
    return row << PL_LG | plane


def traffic(rng, n, port_of, planes=None, rows=6, ids=64, kinds="bs", dly=0, stage=lambda page: 0, batch=0, pitch=1):
    """Random commands with a good chance to meet a page again. kinds: b whole pages, s single beats, p parts."""
    planes = planes or list(range(NP))
    recent, out = {}, []
    for _ in range(n):
        pl = rng.choice(planes)
        r = recent.setdefault(pl, [pitch * rng.randrange(rows)])
        if rng.random() < 0.4:
            r.append(pitch * rng.randrange(rows))
        page = page_of(pl, rng.choice(r[-2:]))
        k = rng.choice(kinds)
        beat, ln = (0, 63) if k == "b" else (rng.randrange(64), 0)
        if k == "p":
            ln = rng.randrange(64 - beat)
        user = stage(page) << 6 | (rng.random() < batch) << 2
        out.append((port_of(pl), rng.randrange(dly + 1), rng.randrange(ids), adr(page, beat), ln, user))
    return out


def spoil(rng, cmds, every):
    """Every so many commands one that cannot be served: address outside, undefined user bits, burst over the end of its
    page, burst of more than a page, address inside a beat, retry stage 1 (right or wrong, as the settings say)."""
    for i in range(0, len(cmds), every):
        p, d, n, a, ln, u = cmds[i]
        cmds[i] = rng.choice([(p, d, n, a | 1 << 35, ln, u), (p, d, n, a, ln, u | 1 << rng.choice([0, 1, 3, 4, 5])),
                              (p, d, n, a & ~0xFFF | rng.randrange(1, 64) << 6, 63, u), (p, d, n, a, 64 + rng.randrange(192), u),
                              (p, d, n, a | rng.randrange(1, 64), ln, u), (p, d, n, a | 1 << rng.randrange(6), ln, u),
                              (p, d, n, a, ln, u | 1 << 6)])
    return cmds


# ---------------------------------------------------------------------------- tests
@cocotb.test()
async def pages(dut):
    """Whole pages, 4 KiB interleave over the ports, then 64 single reads per page."""
    b = await Bench(dut).start()
    n = 3 * NP
    await b.play([(pg % 4, 0, pg // 4, adr(pg), 63, 0) for pg in range(n)])
    one = [(pg % 4, 0, (pg // 4 % 128) << 6 | i, adr(pg, i), 0, 0) for pg in range(n, n + min(NP, 64)) for i in range(64)]
    await b.play(one)
    c = b.check()
    assert c.stat["senses"] == n + min(NP, 64)


@cocotb.test()
async def single_reads_outstanding(dut):
    """Two pages of every plane, or as many as a port has lists for, as 64 single reads each: all of them
    are taken before the first data come."""
    own = NP // 4                                                   # planes per port
    lists = min(2 * own, 1 << LST_LG)
    n = 4 * lists * 64
    b = await Bench(dut, cfg_tr=n // 4 + 300).start()
    await b.cycles(520)                                             # ARREADY is low after a reset
    await b.begin([(p, 0, k << 6 | i, adr(page_of(4 * (k % own) + p, k // own), i), 0, 0)
                   for i in range(64) for k in range(lists) for p in range(4)])
    await b.cycles(n // 4 + 150)
    assert (int(b.d.n_ar.value), int(b.d.n_rl.value)) == (n, 0), (int(b.d.n_ar.value), int(b.d.n_rl.value))
    await b.end()
    c = b.check()
    assert c.stat["senses"] == 4 * lists


@cocotb.test()
async def high_ids(dut):
    """5.3.1 rule 3: the host may number the 64 reads of a page in the upper six bits of the ID. All of them are taken while not a
    single beat goes out, and the page is sensed once."""
    b = await Bench(dut, cfg_rhold=15).start()
    await b.cycles(520)                                             # ARREADY is low after a reset
    await b.begin([(p, 0, k << 8 | p, adr(page_of(p, 2), k), 0, 0) for k in range(64) for p in range(4)])
    await b.cycles(1500)                                            # the pages are there, too
    assert (int(b.d.n_ar.value), int(b.d.n_rl.value)) == (256, 0), (int(b.d.n_ar.value), int(b.d.n_rl.value))
    await b.set(cfg_rhold=0)
    await b.end()
    assert b.check().stat["senses"] == 4


@cocotb.test()
async def page_over_all_ports(dut):
    """4.2: addresses may go from port to port in steps of 64 bytes, so every port reads a quarter of every page. Two pages of each
    plane have a place in its buffers: whatever port asks first, each is sensed once."""
    b = await Bench(dut).start()
    n = 2 * min(NP, 16)
    for turn in range(2):
        pages = [page_of(i % (n // 2), 2 * turn + i // (n // 2)) for i in range(n)]
        cmds = [(k & 3, 0, k >> 2 | i << 4, adr(page, k), 0, 0) for i, page in enumerate(pages) for k in range(64)]
        if turn:
            b.rng.shuffle(cmds)
        await b.play(cmds)
    c = b.check(shared=True)
    assert c.stat["senses"] == 2 * n, c.stat["senses"]


@cocotb.test()
async def mixed(dut):
    """Bursts, parts and single reads mixed, few IDs, every ready stalls, raw errors."""
    b = await Bench(dut, cfg_rstall_pm=300, cfg_nstall_pm=300, cfg_rber=int(4e-3 * 2**32), cfg_cecc_thr=4,
                    cfg_over_pm=500).start()
    own = [b.rng.randrange(4) for _ in range(NP)]
    await b.play(traffic(b.rng, 1500, own.__getitem__, ids=12, kinds="bspps", dly=3))
    c = b.check()
    assert c.stat[CECC] > 20 and c.stat[RETRY] > 5, dict(c.stat)


@cocotb.test()
async def mixed_fast(dut):
    """The same at full speed on few planes: many hits, evictions and waiting ports."""
    b = await Bench(dut, cfg_tr=250).start()
    own = [pl % 4 for pl in range(NP)]
    await b.play(traffic(b.rng, 3000, own.__getitem__, planes=list(range(8)), ids=16384, kinds="bsspp"))
    b.check()
    await b.reset()
    await b.play(traffic(b.rng, 500, lambda pl: 1, planes=list(range(8)), rows=3, ids=4, kinds="ssspb"))
    b.check()


@cocotb.test()
async def shared(dut):
    """All ports want pages of the same planes."""
    b = await Bench(dut, cfg_tr=300, cfg_rstall_pm=200, cfg_rber=int(1e-3 * 2**32), cfg_cecc_thr=3).start()
    await b.play(traffic(b.rng, 3000, lambda pl: b.rng.randrange(4), planes=list(range(12)), rows=5, ids=300, kinds="bssp"))
    b.check(shared=True)


async def retry_until_done(b, cmds):
    """A host that repeats what came back with status 0x6, at the stage it was given."""
    rounds = seen = 0
    while cmds:
        await b.play(cmds)
        new, cmds = b.log().cmds[seen:], []
        seen += len(new)
        for c in new:                       # the stage is in every beat that failed
            stage = next((x[3] >> 6 for x in c.beats if x[3] >> 2 & 15 == RETRY), None)
            if stage is not None:
                cmds.append((c.port, 0, c.id, c.addr, c.len, stage << 6))
        rounds += 1
    return rounds


@cocotb.test()
async def retry_by_host(dut):
    bad = page_of(5, 2)
    b = await Bench(dut, cfg_shift_pm=400, cfg_shift_max=3, cfg_bad_page=bad, cfg_rber=int(3e-4 * 2**32), cfg_over_pm=500).start()
    cmds = [(pg % 4, 0, pg // 4 % 1024, adr(pg), 63, 0) for pg in range(3 * NP)]
    rounds = await retry_until_done(b, cmds)
    c = b.check()
    assert rounds == 4 and c.stat[RETRY] > 100 and c.stat["alien"] > 100, (rounds, dict(c.stat))
    last = [x for x in c.log.cmds if x.page == bad][-1]
    assert last.stage == 3 and last.status() == UECC
    done = {x.page for x in c.log.cmds if all(y[3] >> 2 & 15 in (OK, CECC) for y in x.beats)}       # 0x5: also for blocks read too often
    assert len(done) == 3 * NP - 1


@cocotb.test()
async def retry_by_base_die(dut):
    bad = page_of(6, 1)
    b = await Bench(dut, cfg_retry_host=0, cfg_shift_pm=400, cfg_shift_max=3, cfg_bad_page=bad, cfg_rber=int(3e-4 * 2**32),
                    cfg_rstall_pm=100).start()
    own = [b.rng.randrange(4) for _ in range(NP)]
    cmds = [(own[pg % NP], 0, pg % 1024, adr(pg), 63, 0) for pg in range(3 * NP)]
    await b.play(cmds + traffic(b.rng, 1000, own.__getitem__, rows=3, ids=200, kinds="bsp"))
    c = b.check()
    assert c.stat["repeats"] > 20 and c.stat[RETRY] == 0 and c.stat[UECC] > 0, dict(c.stat)
    # pages that need a later stage than the base die may try
    await b.reset()
    await b.set(cfg_max_lvl=1)
    await b.play(cmds)
    c = b.check()
    assert c.stat[UECC] > 100


@cocotb.test()
async def repeats_next_to_a_latch(dut):
    """The base die senses a page again while the younger page of the plane is in a latch. Senses that differ
    in length bring the pages of several planes at the same time, so these have to wait for their way out."""
    b = await Bench(dut, cfg_retry_host=0, cfg_shift_pm=700, cfg_shift_max=2, cfg_tr=60, cfg_tr_blk=47, cfg_tr_wl=31).start()
    own = [pl % 4 for pl in range(NP)]
    await b.play(traffic(b.rng, 1500, own.__getitem__, rows=30, ids=16384, kinds="s"))
    c = b.check()
    assert c.stat["repeats"] > 300 and c.stat[UECC] == 0, dict(c.stat)


@cocotb.test()
async def stages_ahead(dut):
    """The host may ask for a later stage at once; stages above the last one are refused."""
    b = await Bench(dut, cfg_shift_pm=500, cfg_max_lvl=5, cfg_shift_max=5).start()
    st = {}
    pick = lambda page: st.setdefault(page, b.rng.randrange(8))
    await b.play(traffic(b.rng, 800, lambda pl: pl % 4, rows=8, ids=1000, kinds="bsp", stage=pick))
    c = b.check()
    assert c.stat[FIELD] > 0 and c.stat[UECC] > 0 and c.stat[RETRY] > 0
    # reads of one page at different stages under way at the same time
    for host in (1, 0):
        await b.set(cfg_retry_host=host)
        await b.reset()
        await b.play(traffic(b.rng, 1200, lambda pl: pl % 4, rows=8, ids=1000, kinds="bsp", stage=lambda page: b.rng.randrange(6)))
        c = b.check()
        told = sum(x.got()[0][0] == RETRY and x.got()[0][1] <= x.stage for x in c.log.cmds)     # from the sense of an earlier stage
        assert told > 20 and not c.stat["repeats"] if host else c.stat["repeats"] > 20 and not c.stat[RETRY], (told, dict(c.stat))


@cocotb.test()
async def codes(dut):
    """Status codes of table 12 from the hooks and from bad fields, mixed with good reads."""
    b = await Bench(dut, cfg_retired_pm=150, cfg_pend_pm=100, cfg_blank_pm=100, cfg_over_pm=500, cfg_cecc_thr=2, cfg_rber=int(1.5e-3 * 2**32),
                    cfg_dead=UE_RET, cfg_max_lvl=0, cfg_shift_pm=100, cfg_rstall_pm=100).start()
    rng = b.rng
    cmds = spoil(rng, traffic(rng, 1200, lambda pl: pl % 4, ids=100, kinds="bsp", rows=9, pitch=(1 << BLK_LG) // 2), 5)
    await b.play(cmds)
    c = b.check()
    odd = [x for x in c.log.cmds if x.addr & 63 and not x.addr >> 35 and x.beat + x.len < 64 and not x.user & 0x3B]
    assert len(odd) > 30 and all(x.got() == [(FIELD, 0)] * (x.len + 1) for x in odd), "an address inside a beat was served"
    for code in (OK, ADDR, FIELD, CECC, ERASED, PENDW) + ((DEAD,) if UE_RET else ()):
        assert c.stat[code] > 0, (code, dict(c.stat))


def times(log, t0=0):
    """First and last beat of every command, counted from its AR."""
    return [(c.beats[0][0] - c.t, c.beats[-1][0] - c.t) for c in log.cmds if c.t >= t0]


@cocotb.test()
async def cache_rules(dut):
    """5.3.1 rules 6 to 8, one step at a time."""
    tr = 2000
    b = await Bench(dut, cfg_tr=tr).start()
    d, pl = b.d, NP - 3
    A, B, C, D = (page_of(pl, r) for r in (10, 11, 12, 13))
    p = 2
    await b.play([(p, 0, 1, adr(A), 63, 0)])
    await b.play([(p, 0, 2, adr(A, 7), 0, 0)])                       # hit in an idle plane
    n = len(b.log().senses)
    assert n == 1
    await b.play([(p, 0, 3, adr(B), 63, 0), (p, 100, 4, adr(A, 9), 0, 0), (p, 0, 5, adr(A, 63), 0, 0)])
    log = b.log()
    hit = [c for c in log.cmds if c.id in (2, 4, 5)]
    assert all(c.beats[-1][0] - c.t < 25 for c in hit), [c.beats[-1][0] - c.t for c in hit]   # rule 8, also while B is sensed
    assert [s.page for s in log.senses] == [A, B]
    # a third page has to wait until the older one has been delivered, and takes its place
    await b.set(cfg_rhold=1 << p)
    await b.begin([(p, 0, 6, adr(A), 63, 0), (p, 0, 7, adr(C), 63, 0), (p, 0, 8, adr(B, 1), 0, 0)])
    await b.cycles(2 * tr)
    assert int(d.np_idle.value) == (1 << NP) - 1
    await b.flushed()
    held = [ln for ln in ref.tail(WORK / "rd.log", b.start_at[0]) if ln[0] == "N"]
    assert len(held) == 2, "a page was evicted while its beats were still to be delivered"
    await b.set(cfg_rhold=0)
    await b.end()
    await b.play([(p, 0, 9, adr(B, 3), 0, 0), (p, 0, 10, adr(C, 3), 0, 0)])
    assert [s.page for s in b.log().senses] == [A, B, C]             # B has stayed
    await b.play([(p, 0, 11, adr(A, 0), 0, 0), (p, 0, 12, adr(D, 0), 0, 0), (p, 0, 13, adr(B, 0), 0, 0)])
    c = b.check()
    assert [s.page for s in c.log.senses] == [A, B, C, A, D, B]
    ts = [s.t for s in c.log.senses[3:]]
    assert ts[1] - ts[0] >= tr and ts[2] - ts[1] >= tr               # one at a time


@cocotb.test()
async def independent(dut):
    """Neither a port that does not take its data nor a plane at work stops the others."""
    b = await Bench(dut, cfg_rhold=1).start()
    await b.set(wr_busy=1 << 1)
    slow = [(0, 0, i, adr(page_of(0, i)), 63, 0) for i in range(6)] + [(1, 0, 0, adr(page_of(1, 0)), 63, 0)]
    fast = [(p, 0, 64 + i, adr(page_of(4 + p + 4 * (i % 4), i // 4)), 63, 0) for p in (1, 2, 3) for i in range(24)] if NP > 16 else \
           [(p, 0, 64 + i, adr(page_of(4 + p, i)), 63, 0) for p in (1, 2, 3) for i in range(12)]
    await b.begin(slow + fast)
    await b.cycles(12_000)
    assert int(b.d.n_rl.value) == len(fast), int(b.d.n_rl.value)
    assert int(b.d.rd_pend.value) == 1 << 1 and int(b.d.rd_lat.value) == 0      # what the writer sees of the reads
    await b.set(cfg_rhold=0, wr_busy=0)
    await b.end()
    b.check()


@cocotb.test()
async def first_come(dut):
    """Pages that wait for a port leave in the order in which they came from the array, or a host that
    uses its data in the order of its commands would stand still in front of a full port."""
    b = await Bench(dut, cfg_rhold=2).start()
    planes = [pl for g in (3, 1, 2, 0) for pl in range(g + NP - 4, -1, -4)][:16]
    await b.begin([(1, 80, i, adr(page_of(pl, 7)), 63, 0) for i, pl in enumerate(planes)])
    await b.cycles(2500)
    await b.set(cfg_rhold=0)
    await b.end()
    c = b.check()
    first = [x.beats[0][0] for x in c.log.cmds]
    assert first == sorted(first), first


@cocotb.test()
async def turns(dut):
    """Four ports that want ever new pages of one plane get its places in turn."""
    b = await Bench(dut, cfg_tr=300).start()
    n = 12
    await b.play([(p, 0, i, adr(page_of(9, 4 * i + p), i), 0, 0) for i in range(n) for p in range(4)])
    c = b.check(shared=True)
    who = [s.page >> PL_LG & 3 for s in c.log.senses]
    assert len(who) == 4 * n and all(len(set(who[i:i + 4])) == 4 for i in range(4 * n - 3)), who


@cocotb.test()
async def crowd(dut):
    """More commands for one page than the directory can count, and no port takes data for a while.
    Then two more pages of the plane want its places."""
    b = await Bench(dut, cfg_rhold=15).start()
    a, x, y = (page_of(6, r) for r in (1, 2, 3))
    n = 180
    await b.begin([(p, 0, i, adr(a, (7 * i + p) % 64), 0, 0) for i in range(n) for p in range(4)] +
                  [(p, 0, n + i, adr(pg), 63, 0) for i, pg in enumerate((x, y, a)) for p in (1, 2)])
    await b.cycles(3000)
    assert 200 < int(b.d.n_ar.value) < 4 * n, int(b.d.n_ar.value)
    await b.set(cfg_rhold=0)
    await b.end()
    c = b.check(shared=True)
    assert len(c.log.cmds) == 4 * n + 6


@cocotb.test()
async def long_list(dut):
    """A port asks for one page more often than its list has places, all before the page is there."""
    b = await Bench(dut).start()
    n = 200
    await b.play([(p, 0, i, adr(page_of(4 + p, 1), 5 * i % 64), 0, 0) for i in range(n) for p in range(4)])
    c = b.check()
    assert c.stat["senses"] == 4 and c.stat["hits"] == 4 * (n - 1)


@cocotb.test()
async def same_id(dut):
    """One ID for everything: strictly one after the other. Different IDs overtake."""
    b = await Bench(dut, cfg_tr=1000).start()
    a, h = page_of(8, 1), page_of(12, 1)
    await b.play([(0, 0, 5, adr(h), 63, 0)])
    await b.play([(0, 0, 7, adr(a), 63, 0), (0, 0, 7, adr(h, 1), 0, 0), (0, 0, 8, adr(h, 2), 0, 0)])
    log = b.log()
    x, y = (next(c for c in log.cmds if c.id == 7 and c.page == pg) for pg in (a, h))
    assert y.beats[0][0] > x.beats[-1][0], "commands of one ID out of order"
    await b.play([(p, 0, 3, adr(page_of(p + 4 * b.rng.randrange(NP // 4), i % 3), i % 64), 0, 0) for i in range(40) for p in range(4)])
    # IDs that differ only in one bit must not wait for each other
    ids = [0] + [1 << i for i in range(14)]
    await b.play([(1, 0, i, adr(page_of(1 + 4 * (n % (NP // 4)), 5 + n // (NP // 4))), 63, 0) for n, i in enumerate(ids)])
    c = b.check()
    t = [x for x in c.log.cmds[-len(ids):]]
    assert max(x.t for x in t) - min(x.t for x in t) < 40


@cocotb.test()
async def id_comes_back(dut):
    """The end of one ID at any moment around the arrival of another one that is still in use."""
    b = await Bench(dut, cfg_tr=300).start()
    h = [page_of(p, 1) for p in range(4)]
    await b.play([(p, 0, 0, adr(h[p]), 0, 0) for p in range(4)])
    cmds = []
    for d in range(48):                                             # a hit goes through the port in less
        p = d % 4
        cmds += [(p, 500, 5, adr(page_of(4 + p, d)), 0, 0), (p, 0, 6, adr(h[p], 1), 0, 0), (p, d, 5, adr(h[p], 2), 0, 0)]
    await b.play(cmds)
    b.check()


@cocotb.test()
async def id_table(dut):
    """IDs that share a word of the table of used IDs, given out and given back all the time."""
    b = await Bench(dut, cfg_tr=250).start()
    ids = [top << 9 | word ^ top for word in (0, 1, 0x155) for top in (0, 1, 2, 31)]
    cmds = traffic(b.rng, 4000, lambda pl: pl, planes=[0, 1, 2, 3], rows=2, ids=len(ids), kinds="s", dly=3)
    await b.play([(p, d, ids[i], a, ln, u) for p, d, i, a, ln, u in cmds])
    b.check()


@cocotb.test()
async def batch(dut):
    """5.3.2: regular reads wait for the timer or for a batch read, batch reads do not wait."""
    b = await Bench(dut, cfg_batch_wait=500).start()
    pg = lambda i: page_of(i, 3)
    reg, bat = 0, 1 << 2
    await b.play([(p, 0, i, adr(pg(4 * i + p)), 63, reg) for i in range(2) for p in range(4)])
    log = b.log()
    t0, s = min(c.t for c in log.cmds), [x.t for x in log.senses]
    assert 500 <= s[0] - t0 < 540 and s[-1] - s[0] < 30, (t0, s)
    t1 = int(b.d.now.value)
    await b.play([(0, 0, 9, adr(page_of(8, 4)), 63, bat)])
    log = b.log()
    assert log.senses[-1].t - log.cmds[-1].t < 30
    t2 = int(b.d.now.value)
    await b.play([(0, 0, 1, adr(page_of(12, 4)), 63, reg), (1, 0, 2, adr(page_of(13, 4)), 63, reg), (2, 200, 3, adr(page_of(14, 4)), 63, bat)])
    log = b.log()
    last = [x.t for x in log.senses[-3:]]
    tb = next(c.t for c in log.cmds if c.t > t2 and c.user == bat)
    assert last[0] > tb and last[-1] - tb < 40, (tb, last)
    # the first regular read behind batch reads ends the batch: it waits for the timer again, and those behind it with it
    await b.play([(0, 0, 1, adr(page_of(8, 5)), 63, bat)] + [(p, 10 + 30 * p, 2, adr(page_of(4 + p, 5)), 63, reg) for p in range(4)])
    log = b.log()
    bt, *rt = [c.t for c in log.cmds[-5:]]
    bs, *rs = [x.t for x in log.senses[-5:]]
    assert log.cmds[-5].user == bat and bs - bt < 30 and 500 <= rs[0] - rt[0] < 540 and rs[-1] - rs[0] < 30, (bt, bs, rt, rs)
    await b.play(traffic(b.rng, 400, lambda pl: pl % 4, rows=4, ids=500, kinds="bs", batch=0.02, dly=20))
    b.check()


@cocotb.test()
async def throttle_light(dut):
    for gap in (1, 2, 3, 37):
        b = await Bench(dut, cfg_thr_gap=gap, cfg_nstall_pm=400, cfg_tr=250).start()
        await b.play([(pg % 4, 0, pg // 4, adr(pg), 63, 0) for pg in range(NP + 32)])
        c = b.check()
        t = [s.t for s in c.log.senses]
        d = [y - x for x, y in zip(t, t[1:])]
        assert min(d) >= gap, (gap, min(d))
        assert gap < 37 or sorted(d)[len(d) // 2] <= gap + 4, sorted(d)


@cocotb.test()
async def throttle_severe(dut):
    """9.2: what is in flight is completed, whatever comes gets 0x9. The door of the channel is not in here (hbf_route), and
    it is shut only when every command offered before has been taken and answered: none may be left standing."""
    b = await Bench(dut, cfg_rstall_pm=300).start()
    n = max(100, NP)
    cmds = [(p, 20, i, adr(page_of((4 * i + p) % NP, i // (NP // 4))), 63, 0) for i in range(n) for p in range(4)]
    await b.begin(cmds)
    await b.cycles(900)
    t_on = int(b.d.now.value)
    await b.set(thr_severe=1)
    await b.end()                                           # every command is taken and answered in the heat
    t_off = int(b.d.now.value)
    await b.set(thr_severe=0)
    await b.play(cmds[:4 * NP])
    c = b.check(severe=[(t_on, t_off)])
    old, new, late = ([x for x in c.log.cmds if t0 <= x.t < t1] for t0, t1 in ((0, t_on), (t_on + 5, t_off), (t_off, 1 << 60)))
    assert sum(x.beats[-1][0] > t_on for x in old) > 30, "too little was under way"
    assert sum(x.sense == "blocked" for x in old) <= 12, "commands in flight were not completed"        # three stand at every door
    assert len(new) > 100 and all(x.sense == "blocked" for x in new), "a new command was served"
    assert len(late) == 4 * NP and all(x.status() == OK for x in late)
    assert not [s for s in c.log.senses if max(x.beats[-1][0] for x in old) < s.t < t_off]
    # and the same with commands that are refused for another reason and fill the port: ten bursts of a page with a
    # user field that is not defined, then the heat
    for wait in (10, 100, 300, 700):
        await b.reset()
        t_on = int(b.d.now.value)
        await b.begin([(0, 0, i, adr(page_of(0, i)), 63, 1 << 3) for i in range(10)])
        await b.cycles(wait)
        await b.set(thr_severe=1)
        await b.cycles(3000)
        assert int(b.d.done.value) and int(b.d.idle.value), f"{int(b.d.n_ar.value)} of 10 commands taken, {int(b.d.n_rl.value)} answered"
        await b.set(thr_severe=0)
        await b.flushed()
        c = b.check(severe=[(t_on, 1 << 60)])
        assert c.stat[FIELD] == 640


async def nand_cmd(d, op, page):
    d.wa_op.value, d.wa_plane.value, d.wa_row.value = op, page & NP - 1, page >> PL_LG
    d.wa_valid.value = 1
    await RisingEdge(d.clk)
    while True:                                                      # value before the edge that has just passed
        if int(d.wa_ready.value):
            break
        await RisingEdge(d.clk)
    d.wa_valid.value = 0


async def take_plane(b, pl):
    """The way in for a writer, as hbf_rd_core describes it."""
    d = b.d
    b.busy = getattr(b, "busy", 0) | 1 << pl
    d.wr_busy.value = b.busy
    await b.cycles(8 if LAY else 4)
    while int(d.rd_lat.value) >> pl & 1 or not int(d.np_idle.value) >> pl & 1:
        await RisingEdge(d.clk)


async def program(b, page, words):
    d, pl = b.d, page & NP - 1
    d.wa_plane.value = pl
    for k in range(32):
        d.ni_valid.value, d.ni_beat.value = 1, k
        d.ni_data.value = ref.encode(words[2*k]) | ref.encode(words[2*k + 1]) << 576
        await RisingEdge(d.clk)
    d.ni_valid.value = 0
    await nand_cmd(d, 1, page)
    await b.cycles(5)
    while not int(d.np_idle.value) >> pl & 1:
        await RisingEdge(d.clk)


@cocotb.test()
async def writer(dut):
    """A writer erases and programs blocks next to running reads: planes are handed over cleanly,
    copies in the page buffers are given up, erased pages say so, new data come back."""
    b = await Bench(dut, cfg_tr=400, cfg_tprog=1500, cfg_ters=2500, cfg_rber=int(5e-4 * 2**32), cfg_nstall_pm=100).start()
    d, rng = b.d, b.rng
    blk = ((ROWS >> BLK_LG) - 1) << BLK_LG                           # last block of the planes, for this test alone
    planes = [3, NP - 2]
    old = [page_of(pl, blk + o) for pl in planes for o in range(3)]
    await b.play([(pg % 4, 0, pg % 64 + 64 * (pg >> PL_LG & 3), adr(pg), 63, 0) for pg in old])
    other = [pl for pl in range(NP) if pl not in planes]
    away = traffic(rng, 1500, lambda pl: pl % 4, planes=other, ids=2000, kinds="bsp", dly=8)
    # reads of the planes at work, too: they have to wait and find the old pages of another block
    stay = [(pl % 4, 40, 3000 + i, adr(page_of(pl, i)), 63, 0) for i in range(8) for pl in planes]
    await b.begin(away + stay)
    written, inv = {}, []
    for pl in planes:
        await take_plane(b, pl)
        await nand_cmd(d, 2, page_of(pl, blk))
        await b.cycles(5)
        while not int(d.np_idle.value) >> pl & 1:
            await RisingEdge(d.clk)
        for o in range(2):
            pg = page_of(pl, blk + o)
            written[pg] = [rng.getrandbits(512) for _ in range(64)]
            await program(b, pg, written[pg])
        b.busy &= ~(1 << pl)
        d.wr_busy.value = b.busy
        for o in range(3):                                           # all copies of the block
            d.inv_valid.value, d.inv_page.value = 1, page_of(pl, blk + o)
            await RisingEdge(d.clk)
            inv.append((int(d.now.value), page_of(pl, blk + o)))
        d.inv_valid.value = 0
    await b.end()
    t = int(d.now.value)
    log = b.log()
    assert len(log.writes) == 2 * 3
    b.check(inv=inv, written={})
    # the block is new: two programmed pages, the rest erased. Its first reads carried the old pattern.
    b2 = b.log()
    await b.play([(pg % 4, 0, pg % 64 + 64 * (pg >> PL_LG & 3), adr(pg), 63, 0) for pg in old])
    log = b.log()
    log.cmds, log.senses = log.cmds[len(b2.cmds):], log.senses[len(b2.senses):]
    assert len(log.senses) == len(old), "a copy of a rewritten page was served"
    for k in "CLPU":
        log.other[k] = [x for x in log.other[k] if x[0] >= t]
    c = ref.Check(log, PL_LG, BLK_LG, b.cfg, written=written)
    assert c.stat[ERASED] == 64 * len(planes)


async def forget(b, page, inv, block=False):
    """Hook of the writer: the copy of a page is out of date from now on, or those of its whole block."""
    b.d.inv_valid.value, b.d.inv_page.value, b.d.inv_block.value = 1, page, block
    await RisingEdge(b.d.clk)
    b.d.inv_valid.value = 0
    inv.append((int(b.d.now.value), page, True) if block else (int(b.d.now.value), page))


@cocotb.test()
async def forgotten_copies(dut):
    """A page that is rewritten loses its copy at once; if it is on its way, those who asked before still
    get it, and the next one makes for a new sense. Other pages are not touched."""
    b = await Bench(dut, cfg_tr=500).start()
    A, B, C = (page_of(6, r) for r in (1, 2, 3))
    inv, n = [], lambda: len(b.log().senses)
    await b.play([(2, 0, 1, adr(A), 63, 0), (2, 0, 2, adr(B), 63, 0)])
    for page in (C, page_of(7, 1), page_of(10, 1)):
        await forget(b, page, inv)
    await b.play([(2, 0, 3, adr(A), 63, 0), (2, 0, 4, adr(B), 63, 0)])
    assert n() == 2
    await forget(b, A, inv)
    await b.play([(2, 0, 5, adr(A, 3), 0, 0), (2, 0, 6, adr(B, 3), 0, 0)])
    assert n() == 3
    await b.begin([(2, 0, 7, adr(C), 63, 0), (2, 300, 8, adr(C, 1), 0, 0)])
    await b.cycles(150)
    await forget(b, C, inv)
    await b.end()
    assert n() == 5
    # a whole block: the pages in the buffers and the one on its way are gone, other blocks and planes stay
    size = 1 << BLK_LG
    E, F, G, H = page_of(6, size), page_of(6, 2 * size - 1), page_of(6, 2 * size), page_of(10, size)
    await b.play([(2, 0, i, adr(page), 63, 0) for i, page in enumerate((H, E, F))])
    await forget(b, page_of(6, size + 5 % size), inv, block=True)
    await b.play([(2, 0, i, adr(page, 1), 0, 0) for i, page in enumerate((H, E, F))])
    assert n() == 5 + 3 + 2
    await b.play([(2, 0, 1, adr(G), 63, 0)])
    await forget(b, E, inv, block=True)
    await b.play([(2, 0, i, adr(page, 2), 0, 0) for i, page in enumerate((G, F))])
    assert n() == 10 + 1 + 1
    await b.begin([(2, 0, 7, adr(E), 63, 0), (2, 300, 8, adr(E, 1), 0, 0)])
    await b.cycles(150)
    await forget(b, F, inv, block=True)
    await b.end()
    assert n() == 12 + 2
    b.check(inv=inv)


@cocotb.test()
async def unfinished_writes(dut):
    """5.4.3: a read of a page that is still being written gets the pieces that have arrived and 0xA for the
    others, and the array once the write has ended, at whatever moment that is. Blank blocks: 0x7 without a sense."""
    b = await Bench(dut).start()
    own = [pl % 4 for pl in range(NP)]
    for there, pend, end, kinds, stall in ((500, 300, 0, "bssp", 0), (900, 999, 6000, "bsp", 300), (0, 500, 3000, "s", 0), (999, 999, 0, "b", 0)):
        await b.set(cfg_tr=250, cfg_there_pm=there, cfg_pend_pm=pend, cfg_pend_end=end, cfg_rstall_pm=stall, cfg_blank_pm=200, cfg_over_pm=300)
        await b.reset()
        await b.play(traffic(b.rng, 900, own.__getitem__, rows=12, ids=3000, kinds=kinds, pitch=(1 << BLK_LG) // 2))
        c = b.check()
        assert c.stat[PENDW] > 40 or there > 990, dict(c.stat)            # the case came up often enough
        assert c.stat["pieces"] > 100 or there == 0, dict(c.stat)
        assert c.stat[ERASED] > 0 or pend > 900                 # an unfinished write goes first
    await b.reset()
    await b.play(traffic(b.rng, 900, lambda pl: b.rng.randrange(4), rows=5, ids=3000, kinds="bsp"))
    b.check(shared=True)


@cocotb.test()
async def gap_for_pieces(dut):
    """A core-die channel that brings pages without any gap still lets the pieces of an unfinished write in."""
    b = await Bench(dut, cfg_tr=40, cfg_pend_pm=20, cfg_there_pm=999).start()
    pages = [page_of(2 * (i % (NP // 2)), 1 + i // (NP // 2)) for i in range(1200)]
    await b.play([(k % 4, 0, k % 4096, adr(page, k % 64), 0, 0) for k, page in enumerate(pages)])
    assert b.log().other["G"], "there was always a gap"
    c = b.check(shared=True)
    assert c.stat["pieces"] > 10
    late = [x.beats[-1][0] - x.t for x in c.log.cmds if x.fwd]
    others = [x.beats[-1][0] - x.t for x in c.log.cmds if not x.fwd]
    # A channel that never pauses gives the pieces one gap in 64 cycles: 2.1 us for the 32 pairs of beats of a page, and pages that wait together
    # go one after the other. (With 16 planes there is hardly ever more than one of them, with 128 there are several.)
    span = {}
    for x in c.log.cmds:
        if x.fwd:
            a, e = span.get(x.page, (x.t, 0))
            span[x.page] = min(a, x.t), max(e, x.beats[-1][0])
    queue = max(sum(a <= t < e for a, e in span.values()) for t, _ in span.values())
    b.d._log.info("pieces: %d pages, at most %d at a time, last beat after %d ns, of the others %d ns", len(span), queue, max(late), max(others))
    assert max(late) < max(others) + 3000 + 2100 * (queue - 1), (max(late), max(others), queue)


async def rewrite(b, rng, pages, inv):
    """Pages are rewritten all the time, with the same contents."""
    while True:
        await forget(b, rng.choice(pages), inv, block=rng.random() < 0.3)
        await b.cycles(rng.randrange(1, 150))


async def hot_spells(b, rng, spells):
    """The stack gets too hot now and then."""
    while True:
        await b.cycles(rng.randrange(100, 3000))
        spells.append([int(b.d.now.value), 1 << 60])
        b.d.thr_severe.value = 1
        await b.cycles(rng.randrange(1, 1000))
        spells[-1][1] = int(b.d.now.value)
        b.d.thr_severe.value = 0


async def come_and_go(b, rng):
    """Writers that want planes for a while, any of them at any time."""
    while True:
        b.d.wr_busy.value = rng.getrandbits(NP) & rng.getrandbits(NP) & rng.getrandbits(NP)
        await b.cycles(rng.randrange(1, 200))
        b.d.wr_busy.value = 0
        await b.cycles(rng.randrange(1, 400))


@cocotb.test()
async def anything(dut):
    """Settings and traffic drawn at random, a few short runs with a reset before each; writers take planes
    and rewrite pages meanwhile, and the stack gets too hot."""
    b = await Bench(dut).start()
    rng, pick = b.rng, b.rng.choice
    for _ in range(6):
        cfg = dict(cfg_retry_host=pick((0, 1)), cfg_max_lvl=rng.randrange(8), cfg_cecc_thr=pick((1, 2, 4, 7)),
                   cfg_batch_wait=pick((0, 0, 40, 700)), cfg_thr_gap=pick((0, 0, 1, 5, 30)), cfg_tr=pick((5, 30, 100, 300, 900)),
                   cfg_tr_wl=pick((0, 0, 3, 29)), cfg_tr_blk=pick((20, 60)),
                   cfg_rber=int(pick((0, 5e-4, 3e-3)) * 2**32), cfg_shift_pm=pick((0, 300)), cfg_shift_max=rng.randrange(1, 8),
                   cfg_nstall_pm=pick((0, 300)), cfg_rstall_pm=pick((0, 200, 700)), cfg_retired_pm=pick((0, 100)),
                   cfg_over_pm=pick((0, 500)), cfg_pend_pm=pick((0, 100, 500)), cfg_there_pm=pick((0, 500, 999)),
                   cfg_pend_end=pick((0, 3000, 20000)), cfg_blank_pm=pick((0, 100)), cfg_dead=pick((0, UE_RET)))
        shared, planes = pick((False, True)), rng.sample(range(NP), pick((3, 7, NP)))
        own = [rng.randrange(4) for _ in range(NP)]
        load = dict(rows=pick((3, 9)), ids=pick((3, 40, 16384)), kinds=pick(("s", "b", "bsp", "bsssspp")), dly=pick((0, 4, 60)),
                    batch=pick((0, 0.1)), pitch=pick((1, (1 << BLK_LG) // 2)),
                    stage=pick((lambda page: 0, lambda page: ref.hash32(page, 3) % (cfg["cfg_max_lvl"] + 1),
                                lambda page: rng.randrange(cfg["cfg_max_lvl"] + 1))))
        b.d._log.info("%s shared=%s planes=%d %s", cfg, shared, len(planes), {k: v for k, v in load.items() if k != "stage"})
        await b.set(**cfg)
        await b.reset()
        cmds, inv, spells = traffic(rng, 500, (lambda pl: rng.randrange(4)) if shared else own.__getitem__, planes=planes, **load), [], []
        if rng.random() < 0.4:
            spoil(rng, cmds, pick((2, 7)))
        pages = sorted({x[3] >> 12 for x in cmds if not x[3] >> 35})
        others = [cocotb.start_soon(f(b, random.Random(rng.random()), *args))
                  for f, *args in ((come_and_go,), (rewrite, pages, inv), (hot_spells, spells)) if rng.random() < 0.5]
        await b.play(cmds, limit_us=2000)
        for x in others:
            x.cancel()
        dut.wr_busy.value = dut.inv_valid.value = dut.thr_severe.value = 0
        b.check(shared=shared, inv=inv, severe=spells)


@cocotb.test()
async def reset_in_flight(dut):
    """A reset in the middle of traffic leaves nothing behind."""
    b = await Bench(dut, cfg_rstall_pm=300).start()
    await b.begin([(pg % 4, 0, pg // 4, adr(pg), 63, 0) for pg in range(2 * NP)])
    await b.cycles(900)
    await b.reset()
    await b.play(traffic(b.rng, 600, lambda pl: pl % 4, ids=30, kinds="bsp"))
    b.check()
