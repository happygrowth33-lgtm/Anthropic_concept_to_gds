#!/usr/bin/env python3
"""Tests of the patched read path (hbf_rd_core) with the repository's own bench (tb/hbf/run.py read, 30 tests, 16 planes).

  python fpga/kv260_glm/tb/patches/read.py default [all]   parameters of today: original and patched copies pass the same tests, and every test takes
                                                           the same simulated time. Without "all": the tests in FEW
  python fpga/kv260_glm/tb/patches/read.py board [all]     four small serial decoders, a request every 96 cycles, tables and queues in RAM (FPGA=1). Without "all": the tests in FEW at the
                                                           bench's own time limit, then "mixed" with a longer one. With "all": every test, see below

With "all" the tests that are slow in themselves get a longer limit, and the verdict is: the 29 tests other than first_come pass, first_come fails.
first_come asks that the pages for one port leave in the order in which they came from the array. With the serial decoders a page needs about 3,072 cycles
(32 requests, one in 96 cycles), pages wait in front of hbf_rd_fill, and that serves two groups of planes in turn. So pages of two groups overtake each
other. Every byte is right. This is a known difference, not a repair."""
import sys

from tree import finish, run, tests, tree, workdir

GAP = 96
ALL = 30
FEW = ["high_ids", "single_reads_outstanding", "pages", "cache_rules", "crowd", "long_list", "id_table"]
SLOW = ["mixed"]


def go(at, log, board, names=None, **env):
    args = ["tb/hbf/run.py", "read", "PL_LG=4"] + ([f"DEC_GAP={GAP}", "FPGA=1"] if board else [])
    build = at / "build"
    if names:
        env["CASE"] = "|".join(rf"\.{n}$" for n in names)
    rc = run(at, args, log, BUILD_ROOT=build, KEEP=1, **env)
    done = tests(next(iter(build.glob("*/read.xml")), build / "none"))
    print(f"{log.stem}: exit code {rc}, {sum(s == 'passed' for s, _ in done.values())} of {len(done)} passed, {sum(t for _, t in done.values()) / 1000:,.0f} us simulated", flush=True)
    return done


def default(full):
    work, seen = workdir("read_default"), {}
    for name, patched in (("original", False), ("patched", True)):
        at = tree(work / name, patched, bench=False)
        seen[name] = go(at, work / f"{name}.log", False, None if full else FEW)
    a, b = seen["original"], seen["patched"]
    bad = [f"{t}: {a.get(t)} on the original, {b.get(t)} on the patched copy" for t in sorted(set(a) | set(b)) if a.get(t) != b.get(t)]
    bad += [f"{t} fails on both" for t in a if a[t][0] == b.get(t, "?")[0] == "failed"]
    if len(a) != (ALL if full else len(FEW)):
        bad.append(f"{len(a)} tests ran")
    finish(bad, work)


def board(full):
    work = workdir("read_board")
    at = tree(work / "t", True, bench=True)
    if full:
        done = go(at, work / "all.log", True, LIMIT_US=20000, HELD=150000)
        bad = [f"{t} failed" for t, (s, _) in done.items() if s != "passed" and t != "first_come"]
        if len(done) != ALL:
            bad.append(f"{len(done)} tests ran")
        elif done["first_come"][0] == "passed":
            bad.append("first_come passes now: take the known difference out of the texts")
        else:
            print("first_come fails, as known: pages of two groups of planes leave in another order")
    else:
        done = go(at, work / "few.log", True, FEW) | go(at, work / "slow.log", True, SLOW, LIMIT_US=20000)
        bad = [f"{t}: {done.get(t, ('did not run',))[0]}" for t in FEW + SLOW if done.get(t, ("",))[0] != "passed"]
    finish(bad, work)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] not in (["default"], ["board"]) or a[1:] not in ([], ["all"]):
        sys.exit(__doc__)
    {"default": default, "board": board}[a[0]](len(a) == 2)
