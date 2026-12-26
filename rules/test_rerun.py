#!/usr/bin/env python3
"""rules/rerun.py against benches that lie: a small tree of its own in a temporary folder, with programs instead of simulations. Under a minute.

  python rules/test_rerun.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# What the bench does is chosen by the variable DO. It writes the file of its name, like tb/run.py
BENCH = '''import json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
do, name = os.environ.get("DO", "good"), os.environ["NAME"]
out = ROOT / f"results/{name}.json"
row = {"gbs": 200.0, "results": 7, "wrong": 0}
if do == "late": Path(os.environ["REAL"], "rtl/a.sv").write_text("module a; wire changed; endmodule")
if do == "crash": sys.exit("Error: no memory left")
if do == "quiet": sys.exit(0)
if do == "wrong": row["wrong"] = 3
if do == "empty": row["results"] = 0
if do == "fail": print("** TESTS=2 PASS=1 FAIL=1 SKIP=0 **")
if do == "print": print(json.dumps(row)); sys.exit(0)
if do == "beside": (ROOT / "results/more.json").write_text("[1]")
rows = [row] if do == "one" or name != "two" else [row, row]
if name == "both":
    rows = [r for r in (json.loads(out.read_text()) if out.exists() else [])] + [row | {"command": "NAME=both python tb/run.py " + sys.argv[1]}]
if name == "named": rows = {"note": "text", "measured": {"one": row, "two": row | ({"results": 0} if do == "inner" else {})}}
out.write_text(json.dumps(rows))
'''
CSR = '''import hashlib, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent.parent
def made_from(kind): return hashlib.sha256((ROOT / "rtl/a.sv").read_bytes()).hexdigest()[:8]
def main():
    do = os.environ.get("DO", "good")
    if do == "crash": sys.exit("Error: no memory left")
    f = ROOT / "results/hbf_csr_tests.json"
    d = json.loads(f.read_text())
    d["python tb/hbf_csr/run.py tmr"] = {"passed": 1 if do == "fail" else 2, "failed": ["flips"] if do == "fail" else [], "sources": made_from("tmr")}
    f.write_text(json.dumps(d))
main()
'''
TESTS = "import cocotb\n@cocotb.test()\nasync def flips(dut): pass\n@cocotb.test()\nasync def votes(dut): pass\n"
INDEX = '[group.g]\nstart = ["rtl/a.sv", "tb/run.py"]\nunit = {gbs = "GB/s"}\nsome = ["results"]\n\n' + "".join(
    f'[[file]]\nname = "{n}.json"\ngroup = "g"\ncommand = "NAME={n} python tb/run.py"\n\n' for n in ("x", "two", "both", "named"))
SHOW = '''import json, sys
sys.path[:0] = ["ontology", "rules"]
from stored import Stored
from evidence import Evidence
s, e = Stored(), Evidence()
print(json.dumps({"state": {n: [s.age(f"results/{n}.json", r)[0] for r in s.load(f"results/{n}.json")] for n in ("x", "two", "both")},
                  "faults": {n: [s.faults(f"results/{n}.json", r) for r in s.load(f"results/{n}.json")] for n in ("x", "two", "both")},
                  "named": s.age("results/named.json", s.load("results/named.json"))[0],
                  "tests": {t: e.of(f"tb/hbf_csr/test_tmr.py::{t}")[0] for t in ("flips", "votes")}}))'''
OLD = {"gbs": 100.0, "results": 5, "wrong": 0}


def tree(folder):
    for d in ("rtl", "tb/hbf_csr", "results", "ontology", "rules"):
        (folder / d).mkdir(parents=True)
    for f in ("ontology/stored.py", "ontology/index.py", "rules/rerun.py", "rules/evidence.py"):
        shutil.copy(HERE.parent / f, folder / f)
    both = [OLD | {"command": f"NAME=both python tb/run.py {k}"} for k in "ab"]
    for name, text in {"rtl/a.sv": "module a; endmodule", "tb/run.py": BENCH, "tb/hbf_csr/run.py": CSR, "tb/hbf_csr/test_tmr.py": TESTS, "results/index.toml": INDEX, "results/x.json": json.dumps([OLD]),
                       "results/two.json": json.dumps([OLD, OLD]), "results/both.json": json.dumps(both), "results/named.json": json.dumps({"measured": {"one": OLD, "two": OLD}}),
                       "results/hbf_csr_tests.json": json.dumps({"python tb/hbf_csr/run.py tmr": {"passed": 2, "failed": [], "sources": "00000000"}})}.items():
        (folder / name).write_text(text)


def run(folder, words, do, **more):
    env = {k: v for k, v in os.environ.items() if k not in ("BUILD_ROOT", "RESULTS", "RESULTS_DIR")} | {"DO": do, "REAL": str(folder)} | more
    p = subprocess.run([sys.executable, "-B", "rules/rerun.py", "--run", words], cwd=folder, env=env, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def now(folder):
    p = subprocess.run([sys.executable, "-B", "-c", SHOW], cwd=folder, capture_output=True, text=True)
    if p.returncode:
        sys.exit(p.stderr)
    return json.loads(p.stdout)


def rows(folder, name):
    return json.loads((folder / f"results/{name}.json").read_text())


def cases():
    """(what happens, words, what the bench does, what has to be true afterwards)"""
    fails = lambda name, sign, n=1: lambda f, c, o, d: c == 1 and any(sign in x for x in d["faults"][name][0]) and rows(f, name) == [OLD] * n      # noqa: E731
    yield "a good repeat counts", "x.json", "good", lambda f, c, o, d: c == 0 and d["state"]["x"] == ["today"] and d["faults"]["x"] == [[]] and rows(f, "x")[0]["gbs"] == 200
    yield "rows that are only printed count, too", "x.json", "print", lambda f, c, o, d: c == 0 and d["state"]["x"] == ["today"] and rows(f, "x")[0]["gbs"] == 200
    yield "the command crashes", "x.json", "crash", fails("x", "no memory left")
    yield "the command ends well and writes nothing", "x.json", "quiet", fails("x", "no rows")
    yield "three results are wrong", "x.json", "wrong", fails("x", "wrong = 3")
    yield "nothing was compared", "x.json", "empty", fails("x", "nothing was compared")
    yield "a test failed, the exit code is 0", "x.json", "fail", fails("x", "1 of 2 tests failed")
    yield "one row instead of two", "two.json", "one", fails("two", "only 1 rows instead of 2", 2)
    yield "a source changes during the run", "x.json", "late", lambda f, c, o, d: c == 0 and d["state"]["x"] == ["older"]
    yield "a file beside it is taken along", "x.json", "beside", lambda f, c, o, d: c == 0 and rows(f, "more") == [1]
    yield "one command of two: the other row gets no date", "tb/run.py b", "good", lambda f, c, o, d: c == 0 and sorted(d["state"]["both"]) == ["today", "unknown"] and len(rows(f, "both")) == 2
    yield "one command of two fails: only its row is out", "tb/run.py b", "crash", lambda f, c, o, d: c == 1 and [bool(x) for x in d["faults"]["both"]] == [False, True]
    yield "rows under names: a good repeat counts", "named.json", "good", lambda f, c, o, d: c == 0 and d["named"] == "today" and rows(f, "named")["measured"]["two"]["gbs"] == 200
    yield "rows under names: one of them compared nothing", "named.json", "inner", lambda f, c, o, d: c == 1 and "nothing was compared" in o and rows(f, "named") == {"measured": {"one": OLD, "two": OLD}}
    yield "a test bench passes", "hbf_csr_tests", "good", lambda f, c, o, d: c == 0 and d["tests"] == {"flips": "ok", "votes": "ok"}
    yield "one of its tests fails", "hbf_csr_tests", "fail", lambda f, c, o, d: c == 1 and d["tests"] == {"flips": "failed", "votes": "ok"}
    yield "it crashes before it writes a row: no test counts", "hbf_csr_tests", "crash", lambda f, c, o, d: c == 1 and d["tests"] == {"flips": "failed", "votes": "failed"}
    yield "no command has this name", "nobody", "good", lambda f, c, o, d: c == 1 and "nothing to repeat" in o


def main():
    bad = 0
    with tempfile.TemporaryDirectory() as t:
        for n, (what, words, do, right) in enumerate(cases()):
            f = Path(t) / str(n)
            tree(f)
            code, out = run(f, words, do)
            good = bool(right(f, code, out, now(f)))
            bad += not good
            print("seen  " if good else "MISSED", what, "" if good else f"\n{out}\n{json.dumps(now(f))}")
        f = Path(t) / "again"                               # a repeat that passes takes the failure back
        tree(f)
        first, second = run(f, "x.json", "crash")[0], run(f, "x.json", "good")[0]
        book = [json.loads(x)["verdict"] for x in (f / "results/reruns.jsonl").read_text().splitlines()]
        good = (first, second) == (1, 0) and now(f)["faults"]["x"] == [[]] and book == ["failed", "passed"]
        print("seen  " if good else "MISSED", "a repeat that passes takes the failure back, and both stay in the book")
        bad += not good
        f = Path(t) / "hand"                                # somebody types a number into another row between two repeats
        tree(f)
        run(f, "tb/run.py a", "good")
        d = rows(f, "both")
        next(r for r in d if r["command"].endswith("b"))["gbs"] = 999.0
        (f / "results/both.json").write_text(json.dumps(d))
        code, out = run(f, "tb/run.py a", "good")
        good = now(f)["state"]["both"] == ["unknown", "unknown"] and "changed by hand" in out
        print("seen  " if good else "MISSED", "a number typed into another row of the file is not signed", "" if good else f"\n{out}\n{json.dumps(now(f))}")
        bad += not good
    print(f"{n + 3 - bad} of {n + 3} seen")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
