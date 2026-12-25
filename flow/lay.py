#!/usr/bin/env python3
"""Queue for layouts: every block runs in a container of its own, as many at once as the memory allows. A container goes on
when this script ends; the queue finds it again.

  lay.py add <block> <clock ps> [KEY=value ...] [--steps "finish abstract signoff gates picture"] [--prio 50] [--mem 1500]
                                [--after run,run] [--src <repository>] [--fresh] [--tag text]
      KEY: FILES (paths of the RTL files), PARAMS ("PL_LG 7"), GATE=1 (clock gates), HARD="<width> <height>" (hard macro, metals
      up to M5, pins by flow/pins/<block>.txt), TOP_LAYER=M7, KEEP=2000, UTIL=55 (without HARD), IO_LATENCY=<ps>,
      MACROS="<run> <run>" (runs whose blocks are macros in this one), RAMS=<folder of flow/ram_macro.py>
      The run is called <block>_asap7_<ps>[_<parameters>][_cg][_keep][_hard][_tag]. Its sources are copied when it is added.
  lay.py size <cell area um2> <utilisation %> [width / height]     outline of a hard macro on the grids of the kit
  lay.py status [text]        lay.py show <run>        lay.py wait <run> [<run> ...] [--max seconds]
  lay.py stop <run>           stops the container of that run (yours only)
  lay.py redo <run> [<run> ...] [--steps "signoff"] [--prio 85]    steps behind the layout once more with today's common
                              scripts (pins, abstract, signoff, gates, picture); layout and sources of the run stay as they are
  lay.py redo <run> CHECK_PS=5000   the same with a setting changed (it stays in the job)
  lay.py tidy <run> [<run> ...]     a finished run without the databases of the steps in between (new runs do that by themselves)
  lay.py check <run> [<run> ...]    connectivity, sides of the pins and rule check of a finished layout, in a job <run>.check of its own; the daemon
                              adds it by itself for every layout that is done
  lay.py stale                finished runs whose RTL is no longer that of the repository
  lay.py daemon               one process for the whole machine; the owner of the queue starts it
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, time
from pathlib import Path

HOME = Path(os.environ.get("LAY_HOME", "$S/lay"))
FLOW, RUNS, JOBS, LOG = HOME / "flow", HOME / "runs", HOME / "jobs", HOME / "events.log"
IMAGE = "openroad/orfs:latest"
RESERVE, MOST = 1100, int(os.environ.get("LAY_MOST", "7"))      # MB that stay free for everybody else; containers at once


def name_of(block, ps, kv, tag):
    n = f"{block}_asap7_{ps}"
    if kv.get("PARAMS"): n += "_" + kv["PARAMS"].replace(" ", "")
    return n + ("_cg" if kv.get("GATE") else "") + ("_keep" if kv.get("KEEP") else "") + ("_hard" if kv.get("HARD") else "") + (f"_{tag}" if tag else "")


def state(run):
    p = RUNS / run / "state"
    return p.read_text().split()[0] if p.exists() else "queued"


def snapshot(src, dst, files):
    """Own copy of the sources; times are kept, so that make only repeats what has changed."""
    for f in files:
        (dst / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(src) / f, dst / f)
    for d in {str(Path(f).parent) for f in files}:               # `include files stand beside the sources
        for h in [*Path(src, d).glob("*.svh"), *Path(src, d).glob("*.vh")]: shutil.copy2(h, dst / d / h.name)
    shutil.copytree(FLOW, dst / "flow", dirs_exist_ok=True, ignore=shutil.ignore_patterns("platforms", "__pycache__"))


def no_check(run):
    """The check of a run belongs to its old layout: away with it, the daemon adds a new one."""
    (JOBS / f"{run}.check.json").unlink(missing_ok=True); shutil.rmtree(RUNS / f"{run}.check", ignore_errors=True)


def add(a):
    kv = dict(x.split("=", 1) for x in a.kv)
    run = name_of(a.block, a.ps, kv, a.tag); work = RUNS / run
    for r in (run, run + ".check"):
        if state(r).startswith("run"): sys.exit(f"{r} is running")
    if a.fresh and work.exists(): shutil.rmtree(work)
    files = kv.get("FILES", f"rtl/{a.block}.sv").split()
    snapshot(a.src, work / "src", files)
    (work / "sources.json").write_text(json.dumps({f: hashlib.sha256((work / "src" / f).read_bytes()).hexdigest() for f in files}, indent=1))
    for r in kv.get("MACROS", "").split():
        if not (RUNS / r).exists() and not (JOBS / f"{r}.json").exists() and not Path(r).is_absolute(): sys.exit(f"no run {r}")
    if (work / "state").exists(): (work / "state").unlink()
    no_check(run)
    job = dict(run=run, block=a.block, ps=a.ps, kv=kv, steps=a.steps, prio=a.prio, mem=a.mem, src=str(a.src), added=time.time(),
               after=[x for x in a.after.split(",") if x] + [r for r in kv.get("MACROS", "").split() if not Path(r).is_absolute()])
    JOBS.mkdir(exist_ok=True); (JOBS / f"{run}.json").write_text(json.dumps(job, indent=1))
    print(run)


COMMON = ("all.sh", "signoff.tcl", "gates_in.sh", "render_gds.py", "mdrc.py", "libmdrc.so")


def engine():
    """The geometry engine is compiled here: the container has no compiler."""
    c, so = FLOW / "mdrc.cpp", FLOW / "libmdrc.so"
    if not so.exists() or so.stat().st_mtime < c.stat().st_mtime:
        subprocess.run(["g++", "-O2", "-shared", "-fPIC", "-static-libstdc++", "-static-libgcc", "-o", f"{so}.{os.getpid()}", str(c)], check=True); os.replace(f"{so}.{os.getpid()}", so)


def layout_of(j): return RUNS / j["run"] / f"results/asap7/{j['block']}/base/6_final.gds"


def check(a):
    for run in a.runs:
        j = json.loads((JOBS / f"{run}.json").read_text()); name = run + ".check"; work = RUNS / name
        if not layout_of(j).exists(): sys.exit(f"{run} has no layout")
        if state(name).startswith("run"): sys.exit(f"{name} is running")
        if work.exists(): shutil.rmtree(work)
        engine(); snapshot(FLOW.parent, work / "src", []); (work / "results").mkdir()
        kv = {k: v for k, v in j["kv"].items() if k in ("MACROS", "RAMS")} | dict(CORES="1")
        (JOBS / f"{name}.json").write_text(json.dumps(dict(run=name, of=run, block=j["block"], ps=j["ps"], kv=kv, steps="connect sides drc", prio=a.prio, mem=a.mem, src=str(FLOW.parent), added=time.time(), after=[run]), indent=1))
        print(name)


def redo(a):
    kv = dict(x.split("=", 1) for x in a.runs if "=" in x)
    for run in (x for x in a.runs if "=" not in x):
        p = JOBS / f"{run}.json"; j = json.loads(p.read_text())
        if state(run).startswith("run") or state(run) == "queued": sys.exit(f"{run} is {state(run)}")
        if not layout_of(j).exists(): sys.exit(f"{run} has no layout")
        if state(run + ".check").startswith("run"): sys.exit(f"{run}.check is running")
        engine()
        if "pins" in a.steps.split(): no_check(run)
        for f in COMMON: shutil.copy2(FLOW / f, RUNS / run / "src/flow" / f)
        p.write_text(json.dumps(j | dict(steps=a.steps, kv=j["kv"] | kv, prio=a.prio, mem=a.mem or j["mem"], added=time.time()), indent=1)); (RUNS / run / "state").unlink()
        print(run, a.steps)


def tidy(a):
    for run in a.runs:
        base = layout_of(json.loads((JOBS / f"{run}.json").read_text())).parent
        if state(run) != "done" or not (base / "6_final.odb").exists(): sys.exit(f"{run} is not finished")
        for p in [*base.glob("[2-5]_*.odb"), *base.glob("6_1_*"), base / "6_final.def"]: p.unlink(missing_ok=True)
        shutil.rmtree(RUNS / run / "objects", ignore_errors=True); print("tidy", run)


def docker(*w):
    return subprocess.run(["docker", *w], capture_output=True, text=True, timeout=60)


def start(j):
    work, kv = RUNS / j["run"], j["kv"]
    env = dict(BLOCK=j["block"], NODE="asap7", CLK_PS=j["ps"], UTIL=kv.get("UTIL", "60"), NUM_CORES=kv.get("CORES", "3"), STEPS=j["steps"], IO_LATENCY=kv.get("IO_LATENCY", "0"),
               MACROS=" ".join(re.sub(r"_asap7_.*", "", Path(r).name) for r in kv.get("MACROS", "").split()))
    env |= {k: v for k, v in kv.items() if k not in ("MACROS", "RAMS", "UTIL", "CORES", "IO_LATENCY")}
    m = ["-v", f"{work}/src:/proj:ro", "-v", f"{work}:/work"] + (["-v", f"{RUNS / j['of']}/results:/work/results:ro"] if j.get("of") else [])
    for r in kv.get("MACROS", "").split():
        p = Path(r) if Path(r).is_absolute() else RUNS / r
        m += ["-v", f"{p}:/macros/{re.sub(r'_asap7_.*', '', p.name)}:ro"]
    if kv.get("RAMS"): m += ["-v", f"{Path(kv['RAMS']).resolve()}:/rams:ro"]
    (work / "state").write_text("run:start\n")
    r = docker("run", "-d", "--rm", "--name", "lay_" + j["run"], "--memory", f"{int(j['mem'] * 1.5)}m", "--memory-swap", f"{int(j['mem'] * 1.5)}m",
               "--cpu-shares", str(1024 * max(1, j["prio"] // 5)), *m, *sum((["-e", f"{k}={v}"] for k, v in env.items()), []), IMAGE, "bash", "/proj/flow/all.sh")
    if r.returncode: (work / "state").write_text("failed:docker:1\n")
    log(j["run"], "started" if not r.returncode else "not started: " + r.stderr[-300:])


def log(run, text):
    line = f"{time.strftime('%H:%M:%S', time.gmtime())} {run}: {text}"
    with open(LOG, "a") as f: f.write(line + "\n")
    print(line, flush=True)


def memory():
    """MB available, and MB that the running containers may still take before they reach what they were announced with."""
    free = int(re.search(r"MemAvailable:\s+(\d+)", open("/proc/meminfo").read())[1]) // 1024
    used = {}
    for l in docker("stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}").stdout.splitlines():
        w = l.split(); x = re.match(r"([\d.]+)(B|KiB|MiB|GiB)", w[1]) if len(w) > 1 else None
        used[w[0]] = float(x[1]) * dict(B=1e-6, KiB=1 / 1024, MiB=1, GiB=1024)[x[2]] if x else 0        # "--": it is just starting or ending
    return free, used


def daemon():
    said = {}
    while True:
        try:
            jobs = [json.loads(p.read_text()) for p in JOBS.glob("*.json")]
            free, used = memory()
            for j in jobs:
                s = state(j["run"])
                if s.startswith("run") and "lay_" + j["run"] not in used:
                    time.sleep(2); s = state(j["run"])
                    if s.startswith("run"): (RUNS / j["run"] / "state").write_text(f"failed:gone_in_{s[4:]}:137\n"); s = state(j["run"])
                if said.get(j["run"]) != s:
                    if s != "queued" and (j["run"] in said or s.startswith("run")): log(j["run"], s if s != "done" else "done: " + brief(j["run"]))
                    said[j["run"]] = s
            for j in jobs:
                if not j.get("of") and state(j["run"]) == "done" and layout_of(j).exists() and not (JOBS / f"{j['run']}.check.json").exists(): check(argparse.Namespace(runs=[j["run"]], prio=20, mem=900))
            going = [j for j in jobs if state(j["run"]).startswith("run")]
            room = free - RESERVE - sum(max(0, j["mem"] - used.get("lay_" + j["run"], 0)) for j in going)
            for j in sorted((j for j in jobs if state(j["run"]) == "queued"), key=lambda j: (-j["prio"], j["added"])):
                if len(going) >= MOST: break
                if any(state(x) != "done" for x in j["after"]): continue
                if j["mem"] > room: break                                        # the most important one waits for its memory
                start(j); room -= j["mem"]; going.append(j)
        except (Exception, SystemExit) as e: print("queue:", repr(e), flush=True)
        time.sleep(6)


def rows(run):
    m = re.match(r"(.+?)_asap7_(\d+)", run); base = RUNS / run / f"logs/asap7/{m[1]}/base"; d = {}
    try:
        f = json.loads((base / "6_report.json").read_text()); r = json.loads((base / "5_2_route.json").read_text())
        d = dict(cells=f["finish__design__instance__count__stdcell"], cell_um2=round(f["finish__design__instance__area__stdcell"], 1),
                 macros=f.get("finish__design__instance__count__macros", 0), die_um2=round(f["finish__design__die__area"], 1),
                 route_drc=r["detailedroute__route__drc_errors"], wire_mm=round(r["detailedroute__route__wirelength"] / 1000, 1))
    except (OSError, KeyError): pass
    for c in ("TT", "SS", "FF"):
        p = RUNS / run / f"signoff_{c}.txt"
        if not p.exists(): continue
        t = p.read_text(); mode = None
        for l in t.splitlines():
            w = l.split()
            if w[:1] == ["SIGNOFF"]: d[f"{w[4]}_{c}"] = float(w[5])
            elif "fmax" in w and w[-1] != "inf": d[f"fmax_{c}"] = min(d.get(f"fmax_{c}", 10**6), round(float(w[-1])))
            elif w[:1] == ["POWER"]: mode = w[1]
            elif w[:1] == ["Total"] and c == "TT": d[f"power_{mode}_mw"] = round(float(w[4]) * 1000, 2)
    for w in (RUNS / run, RUNS / f"{run}.check"):
        if (w / "drc.json").exists(): x = json.loads((w / "drc.json").read_text()); d["klayout"], d["klayout_wires"] = x["violations"], x.get("wires", "?")
        if (w / "connect.json").exists(): x = json.loads((w / "connect.json").read_text()); d["connect"] = "clean" if x["clean"] else "FAULTS " + str(x["faults"] or "in the supplies or vias")
        if (w / "sides.json").exists(): d["pins_wrong"] = json.loads((w / "sides.json").read_text())["wrong"]
    return d


SHORT = ("cells", "macros", "die_um2", "route_drc", "wire_mm", "fmax_TT", "fmax_SS", "fmax_FF", "fmax_mhz_TT", "fmax_mhz_SS", "fmax_mhz_FF", "setup_wns_ps_TT",
         "hold_reg_wns_ps_TT", "hold_reg_wns_ps_SS", "hold_reg_wns_ps_FF", "slew_violations_TT", "cap_violations_TT", "power_busy_mw", "klayout", "klayout_wires", "connect", "pins_wrong")


def brief(run):
    d = rows(run)
    return ", ".join(f"{k} {d[k]}" for k in SHORT if k in d) or (RUNS / run / "synth_sta.txt").read_text()[-300:].replace("\n", " ") if d or (RUNS / run / "synth_sta.txt").exists() else ""


def status(a):
    now = time.time()
    for p in sorted(JOBS.glob("*.json"), key=lambda p: p.stat().st_mtime):
        j = json.loads(p.read_text()); s = state(j["run"])
        if a.text and a.text not in j["run"] and a.text not in s: continue
        logs = sorted((RUNS / j["run"]).glob("logs/asap7/*/base/*.log"), key=lambda q: q.stat().st_mtime)
        at = f"  {logs[-1].stem}, {int(now - logs[-1].stat().st_mtime)} s ago" if logs and s.startswith("run") else ""
        print(f"{j['run']:58} prio {j['prio']:3} {s}{at}{'  ' + brief(j['run'])[:230] if s == 'done' else ''}")


def show(a):
    run = a.runs[0]; w = RUNS / run
    print((w / "steps").read_text() if (w / "steps").exists() else state(run)); print(json.dumps(rows(run), indent=1))
    if (w / "synth_sta.txt").exists(): print((w / "synth_sta.txt").read_text()[-600:])
    if state(run).startswith("failed"): print("\n".join((w / "flow.log").read_text(errors="replace").splitlines()[-25:])[-3000:])


def wait(a):
    end = time.time() + a.max
    while time.time() < end and not all(state(r) == "done" or state(r).startswith("failed") for r in a.runs): time.sleep(3)
    for r in a.runs: print(r, state(r), brief(r) if state(r) == "done" else "")


def stale(a):
    for p in sorted(JOBS.glob("*.json")):
        j = json.loads(p.read_text()); q = RUNS / j["run"] / "sources.json"
        if not q.exists(): continue
        old = [f for f, h in json.loads(q.read_text()).items() if not Path(j["src"], f).exists() or hashlib.sha256(Path(j["src"], f).read_bytes()).hexdigest() != h]
        if old: print(j["run"], state(j["run"]), "changed since:", " ".join(old))


def outline(cell_um2, util, ratio=1.0):
    """Width on the pitch of fins and gates (0.432), height on two rows (0.54); the core keeps 1.08 um to the edge."""
    core = cell_um2 / (util / 100); w = math.sqrt(core * ratio)
    w = math.ceil((w + 2.16) / 0.432) * 0.432; h = math.ceil((core / (w - 2.16) + 2.16) / 0.54) * 0.54
    return round(w, 3), round(h, 3)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); q = p.add_subparsers(dest="what", required=True)
    x = q.add_parser("add"); x.add_argument("block"); x.add_argument("ps", type=int); x.add_argument("kv", nargs="*")
    x.add_argument("--steps", default="finish abstract signoff gates picture"); x.add_argument("--prio", type=int, default=50); x.add_argument("--mem", type=int, default=1300)
    x.add_argument("--after", default=""); x.add_argument("--src", default="this repository"); x.add_argument("--fresh", action="store_true"); x.add_argument("--tag", default="")
    x = q.add_parser("size"); x.add_argument("area", type=float); x.add_argument("util", type=float); x.add_argument("ratio", type=float, nargs="?", default=1.0)
    x = q.add_parser("status"); x.add_argument("text", nargs="?", default="")
    for n in ("show", "wait", "stop"): x = q.add_parser(n); x.add_argument("runs", nargs="+"); x.add_argument("--max", type=float, default=540)
    x = q.add_parser("redo"); x.add_argument("runs", nargs="+"); x.add_argument("--steps", default="signoff"); x.add_argument("--prio", type=int, default=85); x.add_argument("--mem", type=int, default=0)
    x = q.add_parser("check"); x.add_argument("runs", nargs="+"); x.add_argument("--prio", type=int, default=20); x.add_argument("--mem", type=int, default=900)
    x = q.add_parser("tidy"); x.add_argument("runs", nargs="+")
    q.add_parser("stale"); q.add_parser("daemon")
    a = p.parse_args()
    if a.what == "size": print(*outline(a.area, a.util, a.ratio))
    elif a.what == "stop":
        for r in a.runs: print(docker("kill", "lay_" + r).stderr.strip() or "stopped", r); (RUNS / r / "state").write_text("failed:stopped:0\n")
    else: dict(add=add, redo=redo, tidy=tidy, check=check, status=status, show=show, wait=wait, stale=stale, daemon=lambda a: daemon())[a.what](a)
