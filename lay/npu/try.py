"""Short trials of my own flow files (floor plan, supplies, pins) before a run waits for hours in the queue.
  python3 try.py <run> [make targets]     default: floorplan; uses the job's settings, the present RTL and the present flow folder
One processor at the lowest share, at most 900 MB, stopped after MAX seconds (480): only for the first steps of small blocks."""
import json, os, re, shutil, subprocess, sys
from pathlib import Path
S = Path("$S"); L = S / "lay"
run, targets = sys.argv[1], sys.argv[2:] or ["floorplan"]
j = json.loads((L / "jobs" / f"{run}.json").read_text()); kv = j["kv"]; work = L / "npu/try" / run; work.mkdir(parents=True, exist_ok=True)
proj = work / "src"; proj.mkdir(exist_ok=True)
def put(src, dst):                  # only what has changed gets a new time, so that make goes on where it was
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() or dst.read_bytes() != src.read_bytes(): shutil.copyfile(src, dst)
for f in (L / "flow").rglob("*"):
    if f.is_file() and "__pycache__" not in f.parts: put(f, proj / "flow" / f.relative_to(L / "flow"))
for f in kv["FILES"].split(): put(L / "rtl_npu" / f, proj / f)
mac = kv.get("MACROS", "").split()
env = dict(BLOCK=j["block"], NODE="asap7", CLK_PS=j["ps"], UTIL="60", NUM_CORES="1", IO_LATENCY=kv.get("IO_LATENCY", "0"), MACROS=" ".join(re.sub(r"_asap7_.*", "", Path(m).name) for m in mac))
env |= {k: v for k, v in kv.items() if k not in ("MACROS", "RAMS", "UTIL", "CORES", "IO_LATENCY")}
m = ["-v", f"{proj}:/proj:ro", "-v", f"{work}:/work"] + sum((["-v", f"{L / 'runs' / r}:/macros/{re.sub(r'_asap7_.*', '', Path(r).name)}:ro"] for r in mac), [])
if kv.get("RAMS"): m += ["-v", f"{kv['RAMS']}:/rams:ro"]
stub = ""
if os.environ.get("STUB"):          # STUB=1: only the ports of the block, no cell, memory or macro in it: shows supplies and pins in seconds, pins.txt
    m, env["MACROS"] = m[:4], ""
    src = kv["FILES"].split() + [f for r in mac for f in json.loads((L / "jobs" / f"{r}.json").read_text())["kv"]["FILES"].split()]
    for f in src: put(L / "rtl_npu" / f, proj / f)
    files = " ".join(f"/proj/{f}" for f in dict.fromkeys(src))
    if kv.get("RAMS"): put(Path(kv["RAMS"]) / "rams.sv", work / "stub_rams.sv"); files += " /work/stub_rams.sv"
    stub = f"""yosys -m slang -p 'read_slang -D SYNTHESIS --unroll-limit=200000 --top {j["block"]} {files}; blackbox {j["block"]}; write_verilog -noattr -blackboxes /work/stub.v' && """
    shutil.copy(L / "npu/pins_try.tcl", work); targets = ["run", "RUN_SCRIPT=/work/pins_try.tcl"]
    if (work / "stub.v").exists() and os.environ["STUB"] == "2": stub = ""          # STUB=2: the ports are as they were
cmd = f"cd /OpenROAD-flow-scripts/flow && source ../env.sh >/dev/null 2>&1 && {stub}nice -n {os.environ.get("NICE", "10")} make DESIGN_CONFIG=/proj/flow/config.mk WORK_HOME=/work {' '.join(targets)}"
name = "npu_try_" + j["block"]
with open(work / "flow.log", "w") as log:
    r = subprocess.run(["timeout", os.environ.get("MAX", "480"), "docker", "run", "--rm", "--name", name, "--cpus", "1", "--cpu-shares", os.environ.get("SHARES", "2048"), "--memory", "900m", "--memory-swap", "900m", *m,
                        *sum((["-e", f"{k}={v}"] for k, v in env.items()), []), os.environ.get("ORFS_IMAGE", "openroad/orfs:latest"), "bash", "-lc", cmd], stdout=log, stderr=log)
subprocess.run(["docker", "rm", "-f", name], capture_output=True)          # a container outlives the client that was stopped
print("return code", r.returncode); print("".join(open(work / "flow.log").readlines()[-12:])[-1800:])
