"""gl_faults.py <run> [n]: after gl_again.sh: writes its result (build/lay_link_gl/log.txt) in the form of flow/gate_test.py and runs the n planted gate faults,
switches in the same build, with one short test after the other until one sees it -> results/gates_<run>.json"""
import os
import hashlib, gzip, json, re, sys
from pathlib import Path
S = Path(os.environ["S"]); sys.path.insert(0, str(S / "lay/flow")); import gate_test as g
run, n, T = sys.argv[1], int((sys.argv + ["3"])[2]), S / "build/lay_link_gl"
test = "tb/link/run.py func HOST=model RX_W=168 WR_MO=0"; text = (T / "log.txt").read_text(errors="replace")
m = [[int(x) for x in r] for r in re.findall(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+) SKIP=(\d+)", text)]; s = [sum(r[i] for r in m) for i in range(4)]
base = S / f"lay/runs/{run}"; mark = lambda b: hashlib.sha256(b).hexdigest()[:12]
src = (T / "rtl/link/hbf_link_dev.sv").read_text(); switch = dict((int(k), l.strip()[:150]) for l in src.splitlines() for k in re.findall(r"planted == (\d+)", l))
row = dict(netlists={run: mark(gzip.open(base / "gates/hbf_link_dev_gl.v.gz").read())}, synthesis=mark((base / "results/asap7/hbf_link_dev/base/1_2_yosys.v").read_bytes()), test=test,
           tests=s[0], passed=s[1], failed=s[2], skipped=s[3], failed_tests=sorted(set(re.findall(r"\*\*\s+(\S+)\s+FAIL\b", text))), faults=[])
out = S / f"lay/link/results/gates_{run}.json"; out.write_text(json.dumps(row, indent=1)); print({k: v for k, v in row.items() if k != "faults"}, flush=True)
for k in range(1, n + 1):
    for t in ("random_free", "random_stalls", "blocked_port", ""):
        x = g.once(T, ["REUSE=1"] + [f"TESTCASE={t}"] * bool(t) + test.split(), k); x["with"], x["gate"], x["seen"] = t or "all", switch.get(k, ""), bool(x["returncode"] or x["failed"])
        if x["seen"]: break
    row["faults"].append(x); out.write_text(json.dumps(row, indent=1)); print("fault", k, json.dumps(x)[:400], flush=True)
