#!/usr/bin/env python3
"""One test after the other, in the background: works through sims.txt (name|command), each line once.
Log: sim/<name>.log, result: a line in sim/done.txt. Lines may be added while it runs. It ends when the file `sim/stop` exists."""
import os, subprocess, time
from pathlib import Path
H = Path(__file__).resolve().parent; S = H.parents[1]
env = dict(os.environ, PATH=f"{S}/eda/bin:{os.environ['PATH']}", BUILD_ROOT=f"{S}/build/lay_npu", JOBS="1", SIM_OPT="-O1", RESULTS=f"{S}/build/lay_npu/results")
Path(env["RESULTS"]).mkdir(parents=True, exist_ok=True)
done = H / "sim/done.txt"; done.touch()
while not (H / "sim/stop").exists():
    have = {l.split()[0] for l in done.read_text().splitlines()}
    todo = [l for l in (H / "sims.txt").read_text().splitlines() if "|" in l and l.split("|")[0].strip() not in have]
    if not todo: time.sleep(5); continue
    name, cmd = [x.strip() for x in todo[0].split("|", 1)]
    t = time.time()
    with open(H / f"sim/{name}.log", "w") as f: r = subprocess.run(["bash", "-c", cmd], cwd=f"{S}/lay/rtl_npu", env=env, stdout=f, stderr=subprocess.STDOUT)
    log = (H / f"sim/{name}.log").read_text(errors="replace")
    import re
    m = re.findall(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", log)
    with open(done, "a") as f: f.write(f"{name} {'ok' if r.returncode == 0 and 'FAIL=0' in log else 'BAD'} rc {r.returncode} tests/pass/fail {m[-1] if m else '-'} {time.time() - t:.0f} s {time.strftime('%H:%M', time.gmtime())}\n")
