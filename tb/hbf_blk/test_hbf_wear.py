"""A hundred thousand rewrites of random blocks: how evenly are the erases spread? -> results/hbf_blk_wear.json

Three answers for the same question:
  design   erase counters read out of the tables of hbf_blk
  rule     "the free block with the fewest erases, the lowest number if there are several", 20 lines of Python, for the same
           sequence of blocks: every counter has to be the same
  theory   uniform rewrites, T per plane. No levelling: a binomial number of erases, sigma grows like sqrt(T). First come first
           served: a block is in use for 1 to n rewrites (geometric, mean NB), then waits for SPARES rewrites: a renewal
           process, variance T * var / mean**3. Fewest erases first: the SPARES most worn blocks of a plane are the free ones,
           a block that is released and is not one of them is taken again at once. So the number N(x) of blocks with x
           erases changes by (n(x-1) - n(x)) / NB per rewrite, n = N without the SPARES highest. In the long run that is an
           exponential distribution below the most worn blocks, and sigma stops growing at (NB + SPARES) / (2 SPARES).
           Exact for many blocks; with 64 + 4 the edge itself moves at random, which adds 10 to 25 %.
"""
import heapq
import json
import math
import os
from pathlib import Path

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer, with_timeout

P = {k: int(v) for k, v in (p.split("=") for p in os.environ["BLK_PARAMS"].split(","))}
NP, NB, SPARES = 1 << P["PL_LG"], 1 << P["LB_W"], P["SPARES"]
NX = NB + SPARES
N = 100_000
WORK = Path(os.environ["WORK"])


def rule(seq, wls):
    """Erases of every physical block of every plane."""
    pec = np.zeros((NP, NX), int)
    at = np.tile(np.arange(NB), (NP, 1))
    free = [set(range(NB, NX)) for _ in range(NP)]
    blank = np.ones((NP, NB), bool)
    for v in seq:
        b, p = int(v) // NP, int(v) % NP
        old = at[p, b]
        new = min(free[p], key=lambda n: (pec[p, n], n))
        if wls == 2 or (blank[p, b] and pec[p, old] <= pec[p, new]):
            new = old
        else:
            free[p].remove(new)
            free[p].add(old)
        blank[p, b] = False
        at[p, b] = new
        pec[p, new] += 1
    return pec


def fewest_first(t, nb=NB, spares=SPARES):
    """sigma after t rewrites of a plane, see `theory`"""
    x = np.arange(int(t / nb + 12 * math.sqrt(t / nb) + 20))
    have = np.zeros(len(x))
    have[0] = nb + spares
    for _ in range(int(t)):
        above = np.cumsum(have[::-1])[::-1] - have
        step = (have - np.clip(spares - above, 0, have)) / nb
        have -= step
        have[1:] += step[:-1]
    mean = (have * x).sum() / have.sum()
    return math.sqrt((have * (x - mean) ** 2).sum() / have.sum())


def long_run(marks, r):
    """The rule alone, for more rewrites than a simulation of the design can do: {rewrites per plane: numbers}"""
    out = {t: [] for t in marks}
    for _ in range(NP):
        pec, at, free = [0] * NX, list(range(NB)), [(0, n) for n in range(NB, NX)]
        for t, b in enumerate(r.integers(0, NB, max(marks)).tolist(), 1):
            old, at[b] = at[b], heapq.heappop(free)[1]
            heapq.heappush(free, (pec[old], old))
            pec[at[b]] += 1
            if t in out:
                out[t].append(list(pec))
    return {t: numbers(np.array(v)) for t, v in out.items()}


def numbers(pec):
    return dict(mean=round(float(pec.mean()), 2), sigma=round(float(pec.std()), 2), least=int(pec.min()), most=int(pec.max()))


def workload(kind, r):
    if kind == "uniform":
        blocks = r.integers(0, NB, N)
    elif kind == "one block of ten gets nine of ten rewrites":
        hot = NB // 10
        blocks = np.where(r.random(N) < 0.9, r.integers(0, hot, N), r.integers(hot, NB, N))
    else:                                       # always the same block of a plane
        blocks = np.zeros(N, int)
    return blocks * NP + r.integers(0, NP, N)


@cocotb.test()
async def wear(dut):
    r = np.random.default_rng(cocotb.RANDOM_SEED)
    cocotb.start_soon(Clock(dut.clk, 1, "ns").start())
    rows = {}
    for kind, wls in (("uniform", 1), ("uniform", 2), ("one block of ten gets nine of ten rewrites", 1), ("one block of every plane gets all rewrites", 1)):
        seq = workload(kind, r)
        (WORK / "seq.hex").write_text("\n".join(f"{v:x}" for v in seq) + "\n")
        dut.wls.value, dut.n.value = wls, N
        dut.rst_n.value = 0
        await Timer(5, "ns")
        dut.rst_n.value = 1
        await with_timeout(RisingEdge(dut.done), 30_000_000, "ns")
        assert int(dut.errors.value) == 0 and int(dut.erases.value) == N
        pec = np.loadtxt(WORK / "pec.txt", int).reshape(NP, NX + 1)[:, :NX]
        same = rule(seq, wls)
        assert (pec == same).all(), f"{kind}: {(pec != same).sum()} counters differ from the rule"
        assert pec.sum() == N
        row = dict(rewrites=N, WLS=("01: the base die levels", "10: the host levels")[wls - 1], design=numbers(pec), counters_equal_to_the_rule=pec.size)
        if kind == "uniform":
            t = N / NP                          # rewrites per plane
            if wls == 2:
                row["theory"] = dict(mean=round(t / NB, 2), sigma=round(math.sqrt(t / NB * (1 - 1 / NB)), 2), note="blocks in use; the spare ones are never used")
                row["design"] = numbers(pec[:, :NB])
            else:
                mean, var = NB + SPARES, NB * (NB - 1)      # geometric with p = 1/NB: var = (1 - p) / p**2
                row["theory"] = dict(mean=round(t / NX, 2), sigma=round(fewest_first(t), 2), note="fewest erases first",
                                     sigma_first_come_first_served=round(math.sqrt(t * var / mean ** 3), 2),
                                     sigma_in_the_long_run=round((NB + SPARES) / (2 * SPARES), 2))
                row["rule_alone_by_rewrites_per_plane"] = long_run((int(t), 25_000, 100_000, 400_000), r)
            off = row["design"]["sigma"] / row["theory"]["sigma"]
            assert 0.8 < off < 1.2, f"spread is {off:.2f} times the theoretical one"
        else:
            row["most_erases_without_levelling"] = int(np.bincount(seq).max())
        rows[f"{kind}, WLS = {'01' if wls == 1 else '10'}"] = row
        dut._log.info("%s: %s", kind, row)
    if not os.environ.get("PLUS"):
        out = dict(command="python tb/hbf_blk/run.py wear PL_LG=4", planes=NP, blocks_of_the_host=NB, spare_blocks=SPARES, seed=int(os.environ.get("SEED", "1")), runs=rows)
        (Path(os.environ["RESULTS"]) / "hbf_blk_wear.json").write_text(json.dumps(out, indent=1) + "\n")
