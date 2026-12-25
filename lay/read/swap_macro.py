#!/usr/bin/env python3
"""swap_macro.py <my waiting run> <old macro run> <new macro run> [dry]: the long phase of a layout goes on with a newer version of a macro that has the same outline and the same pins.
Checked here: same size, same pin shapes, and what the old one blocks covers what the new one blocks (the database keeps the old outline, the router sees that one).
make would begin again at the floor plan, because the new files are younger than it: the results get new times in their old order. At the end `make -n` says what will really run."""
import json, os, re, subprocess, sys, time
from pathlib import Path
L = Path("$S/lay"); run, old, new = sys.argv[1:4]; dry = "dry" in sys.argv[4:]
p = L / f"jobs/{run}.json"; j = json.loads(p.read_text()); block = re.sub(r"_asap7_.*", "", new); base = f"results/asap7/{block}/base/{block}.lef"
if not dry and ((L / f"runs/{run}/state").exists() or not (L / f"runs/{run}/quick.done").exists()): sys.exit(f"{run} is not waiting for its long phase")
if (L / f"runs/{new}/state").read_text().split()[0] != "done": sys.exit(f"{new} is not done")


def lef(r):
    t = (L / f"runs/{r}" / base).read_text(); pins = {m[1]: sorted(re.findall(r"LAYER (\S+) ;|RECT ([\d. -]+) ;", m[2])) for m in re.finditer(r"\n  PIN (\S+)(.*?)\n  END \1", t, re.S)}; obs, lay = {}, ""
    for w in map(str.split, re.search(r"\n  OBS(.*?)\n  END", t, re.S)[1].split("\n")):
        if w[:1] == ["LAYER"]: lay = w[1]
        elif w[:1] == ["RECT"]: obs.setdefault(lay, []).append([float(v) for v in w[1:5]])
    return re.search(r"SIZE ([\d.]+ BY [\d.]+)", t)[1], pins, obs


a, b = lef(old), lef(new)
if a[:2] != b[:2]: sys.exit("outline or pins differ")
for l, rects in b[2].items():
    if not all(any(o[0] <= r[0] and o[1] <= r[1] and o[2] >= r[2] and o[3] >= r[3] for o in a[2].get(l, [])) for r in rects): sys.exit(f"{new} blocks more than {old} on {l}")
print("outline,", len(b[1]), "pins and blocked layers fit")
kv = j["kv"] | dict(MACROS=j["kv"]["MACROS"].replace(old, new)); after = [new if r == old else r for r in j["after"]]
if not dry:
    q = p.with_suffix(".new"); q.write_text(json.dumps(j | dict(kv=kv, after=after), indent=1)); os.replace(q, p); t = time.time() - 200
    for i, f in enumerate(sorted((L / f"runs/{run}/results/asap7/{j['block']}/base").glob("[1-4]_*"), key=lambda f: ([int(x) for x in re.findall(r"^(\d)_(\d)?", f.name)[0] if x] + [9])[:2])): os.utime(f, (t + i, t + i))
env = dict(BLOCK=j["block"], NODE="asap7", CLK_PS=j["ps"], UTIL=kv.get("UTIL", "60"), NUM_CORES=kv.get("CORES", "3"), STEPS="finish", IO_LATENCY=kv.get("IO_LATENCY", "0"), MACROS=" ".join(re.sub(r"_asap7_.*", "", Path(r).name) for r in kv["MACROS"].split()))
env |= {k: v for k, v in kv.items() if k not in ("MACROS", "RAMS", "UTIL", "CORES", "IO_LATENCY")}
m = ["-v", f"{L}/runs/{run}/src:/proj:ro", "-v", f"{L}/runs/{run}:/work:ro", "-v", f"{kv['RAMS']}:/rams:ro"]
for r in kv["MACROS"].split(): m += ["-v", f"{L / 'runs' / r}:/macros/{re.sub(r'_asap7_.*', '', Path(r).name)}:ro"]
o = subprocess.run(["docker", "run", "--rm", "--name", "read_make", "--cpus", "1", "--cpu-shares", "18432", "-m", "500m", *m, *sum((["-e", f"{k}={v}"] for k, v in env.items()), []), "openroad/orfs:latest", "bash", "-c",
    "cd /OpenROAD-flow-scripts/flow && source ../env.sh > /dev/null 2>&1; make -n DESIGN_CONFIG=/proj/flow/config.mk WORK_HOME=/work finish 2>&1"], capture_output=True, text=True, timeout=500).stdout
print("make would run:", ", ".join(dict.fromkeys(re.findall(r"\b([1-6]_\d_\w+|[1-6]_[a-z]\w+|write_binary_libs)\b(?=\.tmp\.log|\.log)", o))) or o[-600:])
