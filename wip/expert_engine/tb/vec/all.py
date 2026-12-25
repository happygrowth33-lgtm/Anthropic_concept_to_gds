#!/usr/bin/env python3
"""Every run behind the numbers in results/vec_*.json, in the right order, one at a time.

  python tb/vec/all.py            tests in all sizes, then check_ref.py, accuracy.py and performance.py
  python tb/vec/all.py norm ...   only these test sets

Writes results/vec_tests.json. The sizes other than the default ones leave their measurements in the
build folder. The planted bugs (tb/vec/mutate.py) and the synthesis (tb/vec/synth.py) have their own scripts.
"""
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RES = Path(os.environ.get("RESULTS", ROOT / "results"))
BUILD = Path(os.environ.get("BUILD_ROOT", ROOT / "build/vec"))
# The last size of a unit has every width and queue different from the default, the queues too short for full speed.
RUNS = [("fn", ""), ("expert", "ROWS=4"), ("swiglu", ""), ("swiglu", "SB_W=9 Q_LG=2"),
        ("norm", ""), ("norm", "AW=7"), ("norm", "AW=8 GAW=11 VW=6 TAG_W=3 POS_W=17 FW=32 BANK_LG=1 Q_LG=2"),
        ("topk", ""), ("topk", "K=16"), ("topk", "K=32"), ("topk", "K=64 BN_W=12 TAG_W=3 Q_LG=3"),
        ("router", ""), ("router", "EXPERTS=40 TOK_W=4 ROWS=4"), ("router", "EXPERTS=64 TOK_W=5 ROWS=8"), ("router", "EXPERTS=72 TOK_W=3 ROWS=2")]


def bench(kind, params):
    """Names of the tests and how each one ended."""
    build = BUILD / "_".join([kind, *(p.replace("=", "") for p in params.split())])
    out = RES if not params else BUILD / "other_sizes"
    out.mkdir(parents=True, exist_ok=True)
    (build / "results.xml").unlink(missing_ok=True)
    p = subprocess.run([sys.executable, str(ROOT / "tb/vec/run.py"), kind, *params.split()], capture_output=True, text=True,
                       env={**os.environ, "BUILD_ROOT": str(BUILD), "RESULTS": str(out), "LONG": "1"})
    if not (build / "results.xml").exists():
        raise SystemExit((p.stdout + p.stderr)[-3000:] + f"\n{kind} {params}: no results")
    cases = {}
    for c in ET.parse(build / "results.xml").iter("testcase"):
        cases[c.get("name")] = "skipped" if c.find("skipped") is not None else "failed" if c.find("failure") is not None or c.find("error") is not None else "passed"
    return cases


def main():
    kinds = sys.argv[1:]
    file = RES / "vec_tests.json"
    old = json.loads(file.read_text())["runs"] if file.exists() else {}
    runs = {}
    for kind, params in RUNS:
        name = f"{kind} {params}".strip()
        if kinds and kind not in kinds:
            if name in old:
                runs[name] = old[name]
            continue
        runs[name] = bench(kind, params)
        print(name, runs[name], flush=True)
    count = {w: sum(v == w for r in runs.values() for v in r.values()) for w in ("passed", "failed", "skipped")}
    file.write_text(json.dumps(dict(command="python tb/vec/all.py", **count, runs=runs), indent=1) + "\n")
    print(count)
    if not kinds:
        for script in ("check_ref.py", "accuracy.py", "performance.py"):
            subprocess.run([sys.executable, str(ROOT / "tb/vec" / script)], check=True, stdout=subprocess.DEVNULL)
    sys.exit(bool(count["failed"]))


main()
