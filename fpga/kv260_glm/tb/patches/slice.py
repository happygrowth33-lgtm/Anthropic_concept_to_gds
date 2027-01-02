#!/usr/bin/env python3
"""Tests of the patched m4_slice with the repository's own bench (tb/run.py m4, tb/test_m4.py).

  python fpga/kv260_glm/tb/patches/slice.py default    parameters of today: original and patched copy give the same results, byte for byte
  python fpga/kv260_glm/tb/patches/slice.py board      one tile, one row, at the expert shape of GLM-5.3-Flash (4,096 x 2,048, a scale per 16 weights):
                                                       8 experts, one channel's share of 16, every result exact; then one wrong bit in a weight, which must be found

What is compared in "default": y.hex (every result of every run) and y.hex.trace (what moved in every microsecond) as they are, and the result
file without its two fields "sources" and "date", which name the changed file and the time of the run."""
import json
import sys

from tree import finish, run, tests, tree, workdir

BOARD = dict(ROWS=1, TILES=1, BANK_LG=2, SLOT_LG=2, XA_W=9, PART_LG=5, HA_W=13, FIFO_LG=5, TAG_W=8)


def files(build):
    return {n: (build / n).read_bytes() for n in ("y.hex", "y.hex.trace") if (build / n).exists()}


def default():
    work = workdir("slice_default")
    args = ["tb/run.py", "m4", "ROWS=4", "HA_W=9", "FIFO_LG=5"]
    bad, seen = [], {}
    for name, patched in (("original", False), ("patched", True)):
        at = tree(work / name, patched, bench=False)
        rc = run(at, args, work / f"{name}.log", FUNC=1, MODEL="small", LAYERS=3, EXPERTS=6, BUILD_ROOT=at / "build", RESULTS_DIR=at / "results")
        build = at / "build/m4_ROWS4_HA_W9_FIFO_LG5"
        res = at / "results/m4_ROWS4_HA_W9_FIFO_LG5.json"
        done = tests(build / "results.xml")
        if rc or not done or any(s != "passed" for s, _ in done.values()):
            bad.append(f"{name}: exit code {rc}, {sum(s == 'passed' for s, _ in done.values())} of {len(done)} tests passed")
        rows = [{k: v for k, v in r.items() if k not in ("sources", "date")} for r in json.loads(res.read_text())] if res.exists() else []
        seen[name] = files(build) | {"tests": done, "result file": json.dumps(rows)}
        print(f"{name}: {len(done)} tests, {len(rows)} rows, {seen[name].get('y.hex', b'').count(b'\n')} results")
    a, b = seen["original"], seen["patched"]
    bad += [f"{k} differs" for k in a if a[k] != b.get(k)]
    bad += [] if len(a) == 4 and a["y.hex"] and a["y.hex.trace"] else ["there is nothing to compare"]
    finish(bad, work)


def board():
    work = workdir("slice_board")
    at = tree(work / "t", True, bench=True)
    params = [f"{k}={v}" for k, v in BOARD.items()]
    bad = []
    for plant in ("", "6"):                                  # word 6 holds codes of weights; this bit changes a result by 128 x 2**-20 only
        log = work / f"board{plant}.log"
        rc = run(at, ["tb/run.py", "m4", *params], log, MODEL="glm53f", LAYERS=1, EXPERTS=8, TOK=1, ATT=0, STAGE=0, PLANT=plant,
                 BUILD_ROOT=at / "build", RESULTS_DIR=at / "results", WARN="-Wno-WIDTHTRUNC -Wno-ASCRANGE")
        text = log.read_text()
        said = next((ln.strip() for ln in text.splitlines() if "M4 case=" in ln or "AssertionError" in ln), "no result")
        if plant:
            print("one wrong bit:", said[:160])
            if rc == 0 or "128 of 128 results, 4 wrong" not in said:    # the image holds two experts in turn: 4 of the 8 have the wrong bit
                bad.append("a wrong bit in a weight has to spoil one group of results in 4 of 8 experts")
        else:
            print("as it is:", said[:400])
            row = json.loads(next((at / "results").glob("m4_*.json")).read_text())[0] if rc == 0 else {}
            want = 8 * (4096 // 16 + 2 * 2048 // 16)
            if rc or row.get("results") != want or row.get("wrong") != 0:
                bad.append(f"exit code {rc}, {row.get('results')} of {want} results, see {log}")
    finish(bad, work)


if __name__ == "__main__":
    kind = sys.argv[1] if len(sys.argv) == 2 else ""
    {"default": default, "board": board}.get(kind, lambda: sys.exit(__doc__))()
