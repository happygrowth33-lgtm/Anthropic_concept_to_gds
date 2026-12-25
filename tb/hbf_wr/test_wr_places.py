"""More write commands than the block has places for (2**CM_LG, 32 of them for refused ones): kind `places` of run.py.

A refused command keeps its place as long as an older one of its port with the same ID has no answer. When all places are
taken, AWREADY stays low for every port until an answer goes out. Behind the link this cannot happen (128 commands per
port); here the players do it on purpose. The random tests are those of test_hbf_wr.py; with UN_LG=3 CM_LG=8 OID_W=4 they
run into the full table all the time.
"""
import os

import cocotb

import test_hbf_wr as other
from bench_wr import NBK, NP, NU, P, Bench, page_of
from ref_wr import LIMIT, OK, TIME

NC = 1 << int(P.get("CM_LG", 10))
KEEP = 32
LONG = int(os.environ.get("LONG", 1))


class Few(Bench):
    """The reference is told how many commands may wait in this build."""
    async def check(self, **kw):
        return await super().check(most=NC - KEEP, **kw)


other.Bench = Few


def open_most(c):
    """Most commands that were under way at a time, from AWREADY to the answer."""
    ev = sorted([(x.t, 1) for x in c.cmds] + [(x.t_b, -1) for x in c.cmds])
    n = top = 0
    for _, d in ev:
        n += d
        top = max(top, n)
    return top


@cocotb.test()
async def no_places(dut):
    """One ID per port, pages that miss a piece, no time limit: everything stops when the places are used up. A time limit ends it."""
    b = await Few(dut).start()
    n = NC + 200
    pages = [page_of(k // NP % NBK, 0, k % NP) for k in range(-(-n // 63))]
    assert len(pages) <= NU
    cmds = [b.cmd(i % 4, 7, pages[i // 63], i % 63) for i in range(n)]
    await b.begin(cmds)
    await b.cycles(12 * n)
    taken = int(dut.n_aw.value)
    await b.cycles(20000)
    assert int(dut.n_aw.value) == taken and NC <= taken <= NC + 16 and int(dut.n_b.value) == 0, (taken, int(dut.n_b.value))
    await b.set(cfg_t_collect=1)
    await b.end()
    c = await b.check()
    assert set(other.codes(c, cmds)) == {TIME, LIMIT} and c.stat["0x4"] >= KEEP and open_most(c) >= NC


@cocotb.test()
async def places_come_back(dut):
    """Whole pages in pieces of 64 bytes, one after the other with one ID, slow core dies: the table is full again and again, nothing is lost."""
    b = await Few(dut, cfg_tprog=6000, cfg_t_collect=16).start()
    n = 3 * NC // 64 * LONG
    pages = [page_of(k // NP % NBK, k // (NP * NBK), k % NP) for k in range(n)]
    cmds = [b.cmd(1, 3, p, i) for p in pages for i in range(64)]
    await b.play(cmds, limit_us=4000)
    c = await b.check()
    assert c.stat["good page"] >= NC // 128 and c.stat["0x4"] >= KEEP and open_most(c) >= NC


@cocotb.test()
async def storm_few_places(dut):
    """Random pages in random pieces."""
    c = await other.storm(dut)
    assert c.stat["0x4"] > 0 or NU > 32


@cocotb.test()
async def storm_few_places_reads(dut):
    """With reads of the pages that wait, and slow core dies."""
    await other.storm(dut, blocks=24, cfg_pw_pm=60, cfg_occ_pm=10, cfg_occ_len=600, cfg_pend_pm=5, cfg_turn=400, cfg_fstall_pm=200, cfg_nstall_pm=200,
                      cfg_wstall_pm=200, cfg_bstall_pm=600)


@cocotb.test()
async def storm_few_places_faults(dut):
    """With failures, blocks that are taken away and planes that are lent."""
    c = await other.storm(dut, blocks=30, cfg_pfail_pm=30, cfg_later_pm=60, cfg_lost_pm=25, cfg_er_pm=2, cfg_ib_pm=150, cfg_lend_pm=10, cfg_pw_pm=20,
                          cfg_occ_pm=4, cfg_occ_len=900, cfg_westall_pm=900, cfg_max_prog=6, cfg_max_erase=3, cfg_lat=40, cfg_bstall_pm=300)
    assert c.stat["0x7"] > 0
