#!/usr/bin/env python3
"""xscan.py [block ...]: do simulation and synthesis read the RTL alike? Reads every block of the queue the way its layout does (yosys, read_slang; the newest
job of each block and its own copy of the sources) and lists each place where an x is an operand of the logic, not just the value of a branch that never comes:
an index out of its range (x[2'(i)] with an int i, whose cast has a sign), a signal that nobody drives. One line per block; details in tmp/xscan/<block>.txt"""
import glob, json, os, re, subprocess, sys, time
S = os.environ["S"]; O = f"{S}/lay/link/tmp/xscan"; os.makedirs(O, exist_ok=True); jobs = {}
for f in sorted(glob.glob(f"{S}/lay/jobs/*.json"), key=os.path.getmtime):
    j = json.load(open(f)); name = os.path.basename(f)[:-5]
    if j.get("block") and j["kv"].get("FILES") and os.path.isdir(f"{S}/lay/runs/{name}/src"): jobs[j["block"], j["kv"].get("PARAMS", "")] = (name, j["kv"])
X = r"\d+'h[0-9a-f]*x[0-9a-fx]*"
for (block, par), (run, kv) in jobs.items():
    if sys.argv[1:] and block not in sys.argv[1:]: continue
    src = f"{S}/lay/runs/{run}/src"; files = [f for f in kv["FILES"].split()]; vol = ["-v", f"{src}:/src:ro", "-v", f"{O}:/o"]; tag = block + ("_" + re.sub(r"\W+", "", par) if par else "")
    if kv.get("RAMS"): vol += ["-v", f"{kv['RAMS']}:/rams:ro"]; files.append("/rams/rams.sv")
    g = " ".join(f"-G {a}={b}" for a, b in zip(*[iter(par.split())] * 2))
    open(f"{O}/{tag}.ys", "w").write(f"read_slang -D SYNTHESIS --keep-hierarchy --compat=vcs --ignore-assertions --top {block} {g} {' '.join(files)}\nproc; opt_clean; bwmuxmap; opt_clean\nwrite_verilog -noattr /o/{tag}.v\n")
    t = time.time()
    r = subprocess.run(["docker", "run", "--rm", "--name", "link_xscan", "--memory", "1500m", "--cpu-shares", "256", "-w", "/src", *vol, "openroad/orfs:latest", "bash", "-c",
                        f"/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys -m slang /o/{tag}.ys"], capture_output=True, text=True)
    if r.returncode or not os.path.exists(f"{O}/{tag}.v"):
        print(f"{tag:40s} not read: " + next((l for l in (r.stdout + r.stderr).splitlines() if "rror" in l), "?")[:160], flush=True); continue
    mod, hits, soft = "", [], 0
    for l in open(f"{O}/{tag}.v"):
        if l.startswith("module "): mod = l.split()[1]
        elif re.search(X, l):
            rhs = l.split("=", 1)[1] if "=" in l else l
            if re.search(rf"\?|^\s*_\d+_\(", rhs) or re.search(rf"^\s*{X};\s*$", rhs) and "assign" not in l: soft += 1                      # the value of a branch, a default
            else: hits.append(f"{mod}: {l.strip()[:300]}")
    os.remove(f"{O}/{tag}.v"); open(f"{O}/{tag}.txt", "w").write("\n".join(hits) + "\n")
    print(f"{tag:40s} {len(hits):4d} x in the logic, {soft:5d} in branches, {time.time() - t:4.0f} s  {run}", flush=True)
