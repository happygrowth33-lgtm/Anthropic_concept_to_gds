"""The bench of the write path as the tests see it: settings, command files, waiting, checking."""
import itertools
import os
import random
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

import ref_wr as ref

P = dict(p.split("=") for p in os.environ["WR_PARAMS"].split(",") if p)
PL_LG, BLK_LG, LB_W, UN_LG = (int(P.get(k, d)) for k, d in (("PL_LG", 7), ("BLK_LG", 10), ("LB_W", 6), ("UN_LG", 6)))
STAGES, OID_W = int(P.get("STAGES", 0)), int(P.get("OID_W", 12))
NP, NPG, NBK, NU = 1 << PL_LG, 1 << BLK_LG, 1 << LB_W, 1 << UN_LG
WORK = Path(os.environ["WORK"])

DEFAULT = dict(cfg_max_units=NU, cfg_max_prog=NP, cfg_max_erase=NP, cfg_t_collect=0, cfg_severe=0, stop=0, flush=0,
               cfg_tprog=1500, cfg_ters=2500, cfg_tr=400, cfg_pfail_pm=0, cfg_nstall_pm=0, bk_valid=0, bk_op=0, bk_page=0,
               cfg_lat=12, cfg_later_pm=0, cfg_lost_pm=0, cfg_er_pm=0, cfg_ib_pm=0, cfg_lend_pm=0, cfg_westall_pm=0, ib_go=0, retire_go=0, ib_which=0, lend_go=0, lend_plane=0,
               cfg_pw_pm=0, cfg_occ_pm=0, cfg_occ_len=100, cfg_fstall_pm=0, look_go=0, look_page=0, occ_go=0, occ_plane=0, cfg_pend_pm=0, cfg_turn=0, pend_go=0, pend_plane=0, cfg_wstall_pm=0, cfg_bstall_pm=0,
               cfg_bhold=0, go=0, note=0, note_n=0, dump_go=0)


def page_of(block, pg, plane):
    """Page as the host sees it."""
    return (block << BLK_LG | pg) << PL_LG | plane


def adr(page, beat=0):
    return page << 12 | beat << 6


class Bench:
    parts = itertools.count(1)

    def __init__(self, dut, **cfg):
        self.d, self.cfg = dut, {**DEFAULT, **cfg}
        self.rng = random.Random(cocotb.RANDOM_SEED)
        self.num = itertools.count(1)
        self.n = 0                              # commands given to the players

    async def start(self):
        for k, v in self.cfg.items():
            getattr(self.d, k).value = v
        cocotb.start_soon(Clock(self.d.clk, 1, "ns").start())
        await self.reset()
        return self

    async def reset(self, wait=True):
        d = self.d
        d.rst_n.value = 0
        await Timer(5, "ns")
        await RisingEdge(d.clk)
        self.path = await self.new_log()
        d.rst_n.value = 1
        self.n = 0
        while wait and not int(d.up.value):
            await Timer(100, "ns")
        await RisingEdge(d.clk)

    async def new_log(self):
        n = next(Bench.parts)
        self.d.note_n.value = n
        self.d.note.value = 1
        await RisingEdge(self.d.clk)
        self.d.note.value = 0
        await RisingEdge(self.d.clk)
        return WORK / f"wr{n}.log"

    async def set(self, **kw):
        for k, v in kw.items():
            self.cfg[k] = v
            getattr(self.d, k).value = v
        await RisingEdge(self.d.clk)

    async def pulse(self, name, **kw):
        await self.set(**kw)
        getattr(self.d, name).value = 1
        await RisingEdge(self.d.clk)
        getattr(self.d, name).value = 0
        await RisingEdge(self.d.clk)

    async def cycles(self, n):
        await Timer(n, "ns")
        await RisingEdge(self.d.clk)

    def cmd(self, port, id, page, beat=0, len=0, user=0, dly=0, hold=0, low=0):
        return port, dly, id, adr(page, beat) | low, len, user, next(self.num), hold

    async def begin(self, cmds):
        """Hands commands to the players: (port, cycles before it or -answers before it, id, address, len, user, number of its
        data, cycles before its beats)"""
        files = [[] for _ in range(4)]
        for p, dly, i, addr, ln, user, num, hold in cmds:
            files[p].append(f"{dly} {i} {addr:x} {ln} {user} {num} {hold}\n")
        for p in range(4):
            (WORK / f"cmd{p}.txt").write_text("".join(files[p]))
        self.n += len(cmds)
        await self.pulse("go")
        await RisingEdge(self.d.clk)

    async def until(self, what, limit_us=400, step=20):
        """Waits until what() is true, looked at every 20 cycles."""
        for _ in range(limit_us * 1000 // step):
            if what():
                return await RisingEdge(self.d.clk)
            await Timer(step, "ns")
        raise AssertionError(f"still waiting after {limit_us} us: {int(self.d.n_b.value)} of {self.n} answers, "
                             f"{int(self.d.n_aw.value)} commands taken")

    async def answers(self, n=None, **kw):
        await self.until(lambda: int(self.d.n_b.value) >= (self.n if n is None else n), **kw)

    async def end(self, **kw):
        await self.until(lambda: int(self.d.done.value) and int(self.d.n_b.value) == self.n, **kw)

    async def play(self, cmds, **kw):
        await self.begin(cmds)
        await self.end(**kw)

    async def rest(self, **kw):
        """Everybody is done with everything."""
        await self.set(cfg_er_pm=0, cfg_ib_pm=0, cfg_lend_pm=0, cfg_pw_pm=0, cfg_occ_pm=0, cfg_pend_pm=0)
        await self.until(lambda: int(self.d.quiet.value), **kw)

    async def check(self, **kw):
        """Waits for the end, reads the array back and goes through the log."""
        await self.rest()
        await self.pulse("dump_go")
        await self.until(lambda: int(self.d.dumped.value), limit_us=2000)
        await self.new_log()                    # closes this one
        c = ref.Check(self.path, PL_LG, BLK_LG, LB_W, self.cfg, places=NU, **kw)
        assert len(c.cmds) == self.n, f"{len(c.cmds)} commands in the log, {self.n} given"
        assert int(self.d.st_units.value) == len(c.m.units)
        self.d._log.info("%d commands: %s; planes %s", len(c.cmds), dict(sorted(c.stat.items())), c.worst)
        if not os.environ.get("KEEPLOG"):
            self.path.unlink()
        return c

    # ------------------------------------------------------------ traffic
    def whole(self, page, port=None, id=None, **kw):
        """A page in one burst."""
        r = self.rng
        return [self.cmd(r.randrange(4) if port is None else port, r.randrange(1 << 14) if id is None else id, page, 0, 63, **kw)]

    def cut(self, page, n, ports=None, ids=1 << 14, **kw):
        """A page in n bursts of random lengths, in any order, over any ports."""
        r = self.rng
        at = [0] + sorted(r.sample(range(1, 64), n - 1)) + [64]
        out = [self.cmd(r.choice(ports or range(4)), r.randrange(ids), page, a, b - a - 1, **kw) for a, b in zip(at, at[1:])]
        r.shuffle(out)
        return out
