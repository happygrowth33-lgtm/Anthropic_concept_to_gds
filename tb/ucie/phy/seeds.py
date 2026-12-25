#!/usr/bin/env python3
"""All tests of the logical PHY once more with other random values: phases, offsets, skews, broken lanes, data, traffic.

  python tb/ucie/phy/seeds.py 2 6          seeds 2 to 6 -> results/ucie_phy_seeds.json
  SETS=train,data ... seeds.py 2 6         some sets only

Every set is built once by run.py; BUILD_ROOT and JOBS as there. Seed 1 is the one of the other records.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
RESULTS = Path(os.environ.get("RESULTS", ROOT / "results"))
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "ucie_phy_seeds"
SETS = os.environ.get("SETS", "tx,rx,sb,train,data").split(",")


def main():
    seeds = range(int(sys.argv[1]), int(sys.argv[2]) + 1)
    WORK.mkdir(parents=True, exist_ok=True)
    out = {"command": " ".join(["python tb/ucie/phy/seeds.py", *sys.argv[1:]]), "seeds": list(seeds), "sets": {}}
    built = set()
    for kind in SETS:
        bench = "pair" if kind in ("train", "data") else kind
        rows = {}
        for s in seeds:
            env = {**os.environ, "SEED": str(s), "REUSE": "1" if bench in built else "0", "RESULTS": str(WORK)}
            env.pop("TESTCASE", None)
            subprocess.run([sys.executable, str(HERE / "run.py"), kind], env=env, stdout=(WORK / f"{kind}_{s}.log").open("w"), stderr=subprocess.STDOUT)
            built.add(bench)
            tests = json.loads((WORK / f"ucie_phy_{kind}_SEED{s}.json").read_text())["tests"]
            rows[s] = [t for t, v in tests.items() if v != "passed"]
            print(f"{kind}, seed {s}: {len(tests)} tests, failed: {', '.join(rows[s]) or 'none'}", flush=True)
        out["sets"][kind] = {"tests_per_seed": len(tests), "failed": {str(s): f for s, f in rows.items() if f}}
    (RESULTS / "ucie_phy_seeds.json").write_text(json.dumps(out, indent=1) + "\n")
    sys.exit(any(x["failed"] for x in out["sets"].values()))


main()
