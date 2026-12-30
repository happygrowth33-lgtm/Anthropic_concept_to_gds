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
  lay.py eco <run> [--hold 6]       repairs hold in the finished layout: delay cells at the pins with less than 6 ps at the fast corner, only their nets
  lay.py eco <run> --link-clock    reconnect the crossed FIFO clocks of hbf_link_dev d19 and reroute three clock nets
                              are routed again (hbf_wr_ctl: 10 processor minutes). A run of its own, <run>_e1, judged like every other one
  lay.py straps <run>     more straps of M6 above the last one of the grid, where the upper rows hang on the free end of M5 (voltage drop) (flow/strap_more.tcl); a run of its own, too, and no cell and no signal moves
                            --window LEFT BOTTOM RIGHT TOP adds straps around an interior drop in micrometres. Repeat for disjoint regions.
  lay.py ends <run>       supply straps that end flush with a strap of M6 (rule V5.M5.EN.1) made 12 nm longer in the finished layout; no cell and no signal moves (flow/strap_ends.tcl)
  lay.py again <run> [<run> ...] [--src <repository>]    on another machine: a run from its job file jobs/<run>.json alone, with the sources of --src
  lay.py tidy <run> [<run> ...]     a finished run without the databases of the steps in between (new runs do that by themselves)
  lay.py check <run> [<run> ...] [--steps "drop"]    connectivity, sides of the pins, formal comparison with the netlist of the
                              synthesis, rule check and voltage drop of a finished layout, in a job
                              <run>.check of its own; the daemon adds it by itself for every layout that is done. --steps: only these once more
  lay.py sim <run> [<run> ...]      the tests of the block with the netlist of its layout, in a job <run>.sim (flow/gate_test.py). plan/sims.json says which
                              test belongs to which block; for blocks that stand there the daemon adds the job by itself for every run that is done
  lay.py read <run> [<run> ...]     the tests of the block with the design as the synthesis has read it, beside its RTL, every register compared at every clock,
                              in a job <run>.read. For blocks in plan/sims.json the daemon adds it as soon as the synthesis is over, and the routing
                              waits for it: a line that slang reads differently from the simulator stops the run there (state failed:misread)
  lay.py quick [text]         clock, power and area of every run after its clock tree, calibrated on the finished layouts (flow/quick.py). The daemon
                              takes every waiting layout as far as that first (a few minutes each, one at a time); the layout goes on from there later
  lay.py stale                finished runs whose RTL is no longer that of the repository
  lay.py daemon               one process for the whole machine; the owner of the queue starts it
"""
import argparse, gzip, hashlib, json, math, os, re, shutil, subprocess, sys, time
from pathlib import Path

def home():
    """The folder with flow/, runs/, jobs/ and plan/ in it. In the repository lay/flow is a link to flow/: the way to this file counts as it was typed, and beside flow/ stands lay/."""
    p = Path(os.path.abspath(__file__)).parents[1]; return Path(os.path.abspath(os.environ["LAY_HOME"])) if "LAY_HOME" in os.environ else p / "lay" if (p / "lay").is_dir() else p


HOME = home()
SRC = next((p for p in (HOME / "src", *HOME.parents) if (p / "rtl").is_dir()), Path("."))      # repository: a link lay/src, or the folder around lay/
FLOW, RUNS, JOBS, LOG = HOME / "flow", HOME / "runs", HOME / "jobs", HOME / "events.log"
IMAGE = "openroad/orfs:latest"
RESERVE, MOST = 1100, int(os.environ.get("LAY_MOST", "7"))      # MB that stay free for everybody else; containers at once


def name_of(block, ps, kv, tag):
    n = f"{block}_asap7_{ps}"
    if kv.get("PARAMS"): n += "_" + kv["PARAMS"].replace(" ", "")
    return n + ("_cg" if kv.get("GATE") else "") + ("_keep" if kv.get("KEEP") else "") + ("_hard" if kv.get("HARD") else "") + (f"_{tag}" if tag else "")


def state(run):
    p = RUNS / run / "state"
    for _ in range(20):
        if not p.exists(): return "queued"
        if w := p.read_text().split(): return w[0]
        time.sleep(0.05)                                                          # empty: a job is just writing it
    return "run:unknown"


def snapshot(src, dst, files):
    """Own copy of the sources; times are kept, so that make only repeats what has changed."""
    for f in files:
        (dst / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(src) / f, dst / f)
    for d in {str(Path(f).parent) for f in files}:               # `include files stand beside the sources
        for h in [*Path(src, d).glob("*.svh"), *Path(src, d).glob("*.vh")]: shutil.copy2(h, dst / d / h.name)
    shutil.copytree(FLOW, dst / "flow", dirs_exist_ok=True, ignore=shutil.ignore_patterns("platforms", "__pycache__"))


def put(p, x):
    """Written beside it and moved there: the daemon and everybody's status read these files at any time."""
    q = p.with_suffix(f".new{os.getpid()}"); q.write_text(json.dumps(x, indent=1)); os.replace(q, p)


def no_check(run):
    """Checks and simulations of a run belong to its old layout: away with them, the daemon adds new ones."""
    for x in ("check", "sim", "read"): (JOBS / f"{run}.{x}.json").unlink(missing_ok=True); shutil.rmtree(RUNS / f"{run}.{x}", ignore_errors=True)


def is_path(r): return bool(r) and (Path(r).is_absolute() or "/" in r)


def add(a):
    kv = dict(x.split("=", 1) for x in a.kv)
    src = a.src if a.src and a.src != "this repository" and not a.src.startswith("$S/") and Path(a.src, "rtl").is_dir() else here(a.src) if a.src and a.src not in ("this repository",) and not a.src.startswith("$S/") and Path(here(a.src), "rtl").is_dir() else str(SRC)
    run = name_of(a.block, a.ps, kv, a.tag); work = RUNS / run; before = JOBS / f"{run}.json"
    for r in (run, run + ".check", run + ".sim", run + ".read"):
        if state(r).startswith("run"): sys.exit(f"{r} is running")
    if a.fresh and work.exists(): shutil.rmtree(work)
    files = kv.get("FILES", f"rtl/{a.block}.sv").split()
    # the common power grid (flow/pdn.tcl) for every job that has no floor plan yet
    if not list(work.glob("results/asap7/*/base/2_4_floorplan_pdn.odb")) or before.exists() and "GRID" in json.loads(before.read_text())["kv"]: kv["GRID"] = "1"
    snapshot(src, work / "src", files)
    (work / "sources.json").write_text(json.dumps({f: hashlib.sha256((work / "src" / f).read_bytes()).hexdigest() for f in files}, indent=1))
    if kv.get("RAMS") and not Path(here(kv["RAMS"])).exists(): sys.exit(f"no RAMS folder {kv['RAMS']}")
    for r in kv.get("MACROS", "").split():
        if is_path(r):
            if not Path(here(r)).exists(): sys.exit(f"no macro folder {r}")
        elif not (RUNS / r).exists() and not (JOBS / f"{r}.json").exists(): sys.exit(f"no run {r}")
    if (work / "state").exists(): (work / "state").unlink()
    no_check(run); (work / "quick.done").unlink(missing_ok=True)
    job = dict(run=run, block=a.block, ps=a.ps, kv=kv, steps=a.steps, prio=a.prio, mem=a.mem, src=str(src), added=time.time(),
               after=[x for x in a.after.split(",") if x] + [r for r in kv.get("MACROS", "").split() if not is_path(r)])
    JOBS.mkdir(exist_ok=True); put(JOBS / f"{run}.json", job)
    print(run)


def here(p):
    """A folder of the machine that a job or a test comes from, on this one: /.../lay/x, or lay/x as the repository writes it, is HOME/x. Names of runs stay as they are."""
    return p if "/" not in p or p.startswith("/") and Path(p).exists() else str(HOME / re.split(r"(?:^|/)lay/", p, maxsplit=1)[-1])


def again(a):
    """On another machine: lay/jobs/<run>.json is there, the folder of the run is not. Sources from --src or the repository around lay/, everything else from the job file."""
    for run in a.runs:
        j = json.loads((JOBS / f"{run}.json").read_text()); kv = {k: " ".join(here(x) for x in v.split()) if k in ("RAMS", "MACROS") else v for k, v in j["kv"].items() if k != "GRID"}; name = name_of(j["block"], j["ps"], kv, "")
        if (RUNS / run).exists(): sys.exit(f"{run} is there already")
        if j.get("eco_of") or j.get("of"):
            parent = j.get("eco_of") or j["of"]
            command = j["steps"].split()[0] if j.get("eco_of") else "check"
            options = ""
            if command == "straps":
                options = "".join(" --window " + win for win in re.findall(r"\{([^}]+)\}", kv.get("STRAP_WINDOWS", "")))
            elif command == "eco":
                options = " --link-clock" if kv.get("ECO_LINK_CLOCK") else " --hold " + str(kv.get("ECO_HOLD", 6))
            sys.exit(f"{run} is made from the finished layout {parent}: lay.py {command} {parent}{options}")
        src = a.src or (here(j["src"]) if Path(here(j["src"]), "rtl").is_dir() else str(SRC)); lost = [p for k in ("RAMS", "MACROS") for p in kv.get(k, "").split() if "/" in p and not Path(p).is_dir()]
        lost += [f"{src}/{f}" for f in kv.get("FILES", f"rtl/{j['block']}.sv").split() if not Path(src, f).is_file()]
        if lost: sys.exit(f"{run} needs what is not here: " + " ".join(lost))
        add(argparse.Namespace(block=j["block"], ps=j["ps"], kv=[f"{k}={v}" for k, v in kv.items()], tag=run[len(name) + 1:], src=src, after=",".join(j["after"]), fresh=False,
                               steps=j["steps"] if "finish" in j["steps"] else "finish abstract signoff gates picture", prio=j["prio"], mem=j["mem"]))


# scripts that make does not look at: every job takes them as they are when it starts
COMMON = ("all.sh", "signoff.tcl", "busy.tcl", "drop.tcl", "gates_in.sh", "render_gds.py", "mdrc.py", "libmdrc.so", "connect.py", "lec.py", "lec_rtl.py", "pin_sides.py", "drc_asap7.py", "drc_own.py", "gate_test.py", "eco.tcl", "strap_ends.tcl", "strap_more.tcl")


def engine():
    """The geometry engine is compiled here: the container has no compiler."""
    c, so = FLOW / "mdrc.cpp", FLOW / "libmdrc.so"
    if not so.exists() or so.stat().st_mtime < c.stat().st_mtime:
        subprocess.run(["g++", "-O2", "-shared", "-fPIC", "-static-libstdc++", "-static-libgcc", "-o", f"{so}.{os.getpid()}", str(c)], check=True); os.replace(f"{so}.{os.getpid()}", so)


SHORT_STEPS = {"pins", "abstract", "signoff", "gates", "picture", "connect", "sides", "lec", "rtl", "drc", "drop"}


def layout_of(j): return RUNS / j["run"] / f"results/asap7/{j['block']}/base/6_final.gds"


def need(j, steps):
    """Memory of a check in MB: shapes for the rule check, the power grid over the whole area for the voltage drop (measured: 1,035 hbf_wr_dir, 1,644 hbf_blk),
    the logic for the proof against the RTL (1,030 hbf_rd_port, 2,700 hbf_ecc_dec)"""
    p = RUNS / j["run"] / f"logs/asap7/{j['block']}/base/6_report.json"; um2 = json.loads(p.read_text())["finish__design__die__area"] if p.exists() else 5e4
    net = layout_of(j).with_name("1_2_yosys.v"); logic = net.stat().st_size / 1e6 if net.exists() else 0
    # A single rail of the 1296 um wide band still needs a large factorization.
    grid = 10000 if j["block"] == "hbf_die_band" and "drop" in steps else 0
    return round(max(grid, 500 + 8 * (layout_of(j).stat().st_size >> 20) + 0.012 * um2 * ("drop" in steps), 300 * logic * ("rtl" in steps)))


def check(a):
    for run in a.runs:
        j = json.loads((JOBS / f"{run}.json").read_text()); name = run + ".check"; work = RUNS / name
        if not layout_of(j).exists(): sys.exit(f"{run} has no layout")
        if state(name).startswith("run"): sys.exit(f"{name} is running")
        if work.exists() and not a.steps: shutil.rmtree(work)                      # --steps: only these again, the other results stay
        if work.exists(): shutil.rmtree(work / "src", ignore_errors=True); [(work / f"{s}.json").unlink(missing_ok=True) for s in a.steps.split()]; (work / "state").unlink(missing_ok=True)
        engine(); snapshot(FLOW.parent, work / "src", []); (work / "results").mkdir(exist_ok=True)
        kv = {k: v for k, v in j["kv"].items() if k in ("MACROS", "RAMS", "DROP_TRACKS", "CHECK_PS", "CLK_PORT")} | dict(CORES="1")
        put(JOBS / f"{name}.json", dict(run=name, of=run, block=j["block"], ps=j["ps"], kv=kv, steps=(steps := a.steps or "connect sides lec rtl drc drop"), prio=a.prio, mem=a.mem or need(j, steps), src=str(FLOW.parent), added=time.time(), after=[run]))
        print(name)


def sims():
    """plan/sims.json: {block: {read: command of the tests for the design as the synthesis has read it, before the layout; test: command for the finished
    netlist (alone it is used for both), src: repository (left out: where the run came from), faults, pair, mem, bench_reset: use the reset edge driven before the first clock in gate tests,
    inside: where a bench that looks
    into the block finds it (dut.u_disp), known: tests that fail with
    the RTL alone too (a,b), fault_test: shorter command for the planted faults}}"""
    p = HOME / "plan/sims.json"; return json.loads(p.read_text()) if p.exists() else {}


def origins(run):
    """A run and the one whose layout it repairs (lay.py eco): their synthesis is the same, so what was found out about one is true of the other, as long as the marks agree."""
    p = JOBS / f"{run}.json"; return [run] + ([json.loads(p.read_text())["eco_of"]] if p.exists() and "eco_of" in json.loads(p.read_text()) else [])


def tested(run, block):
    """The step "read" asks whether the synthesis has read the RTL as the simulator does. Tests that passed on a netlist answer it as well: on the finished
    one (<run>.sim), or on the one of the synthesis (plan/synth_tests.json: the owner ran them, the marks were checked before the line was entered)."""
    p, gl, base = HOME / "plan/synth_tests.json", RUNS / run / f"gates/{block}_gl.v.gz", RUNS / run / f"results/asap7/{block}/base/1_2_yosys.v"
    for r in origins(run) if p.exists() and base.exists() else ():
        x = json.loads(p.read_text()).get(r)
        if x and x["passed"] and not x["failed"] and x["synthesis"] == mark_of(base): return x
    p = RUNS / f"{run}.sim/sim.json"; x = json.loads(p.read_text()) if p.exists() and gl.exists() else None
    return x if x and x["passed"] and not x["failed"] and x["netlists"].get(run) == mark_of(gl) else None


def rtlil(run, block): return RUNS / run / f"results/asap7/{block}/base/1_1_yosys_canonicalize.rtlil"


marks = {}


def mark_of(f):
    """Mark of a file, of its text if it is packed; computed once for each state of the file, the daemon asks every few seconds."""
    k = (str(f), f.stat().st_mtime_ns); marks[k] = marks.get(k) or hashlib.sha256(gzip.open(f).read() if f.suffix == ".gz" else f.read_bytes()).hexdigest()[:12]; return marks[k]


def read_of(run, block):
    """What the step "read" said about the design that the synthesis has read last; None: nothing yet."""
    f = rtlil(run, block)
    for r in origins(run) if f.exists() else ():
        p = RUNS / f"{r}.read/read.json"; x = json.loads(p.read_text()) if p.exists() else None
        if x and x["read"].get(r) == mark_of(f): return x
    return None


def sim(a):
    """The host's compiler and simulator work in the container (its /usr, read only); only the folder of this test can be written."""
    for run in a.runs:
        j = json.loads((JOBS / f"{run}.json").read_text()); name = f"{run}.{a.what}"; work = RUNS / name; t = sims().get(j["block"]); read = a.what == "read"
        gl = rtlil(run, j["block"]) if read else RUNS / run / f"gates/{j['block']}_gl.v.gz"
        if not t: sys.exit(f"{j['block']} is not in plan/sims.json")
        if not gl.exists(): sys.exit(f"{run} has no {gl.name}")
        if state(name).startswith("run"): sys.exit(f"{name} is running")
        if work.exists(): shutil.rmtree(work)
        snapshot(FLOW.parent, work / "src", []); tree = HOME.parent / "build/lay_sign" / name; tree.mkdir(parents=True, exist_ok=True)
        # A restored job can name a checkout on the original machine. Use this checkout's
        # bench when neither the test owner nor the job has a local copy.
        src = next((p for p in (here(t.get("src", j["src"])), j["src"]) if Path(p, "tb").is_dir()), str(SRC))
        # The adapter's counters and retry memory have the layout widths. For a
        # side-by-side run, apply the bench's memory errors to both implementations.
        adapter = SRC / "lay/host/ucie_src.sh"
        if j["block"] == "ucie_adapter_wrap" and re.search(r"\bCNT_W\s+32\b", j["kv"].get("PARAMS", "")) and adapter.is_file():
            src = str(work / "bench")
            subprocess.run(["bash", str(adapter), src, "read" if read else "gates"], check=True)
        args = f"{run} --src {src} --tree {tree} --json /work/{a.what}.json " + (f"--inside {t['inside']} " if t.get("inside") and (read or t.get("pair")) else "") + (f"--read -- {t.get('read') or t['test']}" if read else f"--faults {t.get('faults', 3)}{' --pair' if t.get('pair') else ''}{' --bench-reset' if t.get('bench_reset') else ''}{' --known ' + t['known'] if t.get('known') else ''} -- {t['test']}{' --- ' + t['fault_test'] if t.get('fault_test') else ''}")
        put(JOBS / f"{name}.json", dict(run=name, of=run, block=j["block"], ps=j["ps"], kv=dict(SIM=args), steps=a.what, prio=a.prio, mem=a.mem or t.get("mem") or (1500 if read else 700 + (gl.stat().st_size >> 10)), src=str(FLOW.parent), added=time.time(), after=[] if read else [run]))
        print(name)


def redo(a):
    kv = dict(x.split("=", 1) for x in a.runs if "=" in x)
    for run in (x for x in a.runs if "=" not in x):
        p = JOBS / f"{run}.json"; j = json.loads(p.read_text())
        if state(run).startswith("run") or state(run) == "queued": sys.exit(f"{run} is {state(run)}")
        if not layout_of(j).exists(): sys.exit(f"{run} has no layout")
        for x in (".check", ".sim"):
            if state(run + x).startswith("run"): sys.exit(f"{run}{x} is running")
        engine()
        if "pins" in a.steps.split(): no_check(run)
        for f in COMMON: shutil.copy2(FLOW / f, RUNS / run / "src/flow" / f)
        put(p, j | dict(steps=a.steps, kv=j["kv"] | kv, prio=a.prio, mem=a.mem or j["mem"], added=time.time())); (RUNS / run / "state").unlink()
        print(run, a.steps)


def tidy(a):
    for run in a.runs:
        base = layout_of(json.loads((JOBS / f"{run}.json").read_text())).parent
        if state(run) != "done" or not (base / "6_final.odb").exists(): sys.exit(f"{run} is not finished")
        for p in [*base.glob("[2-5]_*.odb"), *base.glob("6_1_*"), base / "6_final.def"]: p.unlink(missing_ok=True)
        shutil.rmtree(RUNS / run / "objects", ignore_errors=True); print("tidy", run)


def docker(*w):
    return subprocess.run(["docker", *w], capture_output=True, text=True, timeout=60)


def quick(j):
    """MB for the first phase of a layout (synthesis, placement, clock tree; the rest needs more); 0: none, or already behind it."""
    if "finish" not in j["steps"].split() or (RUNS / j["run"] / "quick.done").exists(): return 0
    return int(j["kv"].get("QUICK_MEM", max(700, 0.6 * j["mem"])))


def start(j, first=False):
    work, kv = RUNS / j["run"], j["kv"]
    steps, mem, share = ("quick", quick(j), 40) if first else (j["steps"], j["mem"], 40 if j["steps"] == "read" else max(1, j["prio"] // 5))      # what others wait for
    engine()
    for f in COMMON: shutil.copy2(FLOW / f, work / "src/flow" / f)
    env = dict(BLOCK=j["block"], NODE="asap7", CLK_PS=j["ps"], UTIL=kv.get("UTIL", "60"), NUM_CORES=kv.get("CORES", "3"), STEPS=steps, IO_LATENCY=kv.get("IO_LATENCY", "0"),
               MACROS=" ".join(re.sub(r"_asap7_.*", "", Path(r).name) for r in kv.get("MACROS", "").split()))
    env |= {k: v for k, v in kv.items() if k not in ("MACROS", "RAMS", "UTIL", "CORES", "IO_LATENCY")}
    m = ["-v", f"{work}/src:/proj:ro", "-v", f"{work}:/work"] + (["-v", f"{RUNS / j['of']}/results:/work/results:ro"] if j.get("of") else [])
    for r in kv.get("MACROS", "").split():
        p = Path(here(r)) if is_path(r) else RUNS / r
        m += ["-v", f"{p.resolve()}:/macros/{re.sub(r'_asap7_.*', '', p.name)}:ro"]
    if kv.get("RAMS"): m += ["-v", f"{Path(here(kv['RAMS'])).resolve()}:/rams:ro"]
    if kv.get("SIM"):                                                             # see sim()
        top = HOME.parent; m = ["-v", "/usr:/usr:ro", "-v", "/etc/alternatives:/etc/alternatives:ro", "-v", f"{top}:{top}:ro", "-v", f"{work}/src:/proj:ro", "-v", f"{work}:/work"]
        m += ["-v", f"{top}/build/lay_sign/{j['run']}:{top}/build/lay_sign/{j['run']}"]
    (work / "state").write_text("run:quick\n" if first else "run:start\n")
    r = docker("run", "-d", "--rm", "--name", "lay_" + j["run"], "--memory", f"{max(1500, int(mem * 1.5))}m", "--memory-swap", f"{max(1500, int(mem * 1.5))}m",      # the picture of a small block needs more than its layout
               "--cpu-shares", str(1024 * share), *m, *sum((["-e", f"{k}={v}"] for k, v in env.items()), []), IMAGE, "bash", "/proj/flow/all.sh")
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


def owed(j, first, have):
    """MB that a running job may still take. The peak of a layout comes twice, for minutes: in the global routing and in the report at the end. The hours of the
    detailed routing between them need half of it, so then only 40 % of the rest is kept free. The tests ("read", "sim") need their most while they are being built."""
    rest = max(0, (quick(j) if first else j["mem"]) - have)
    if j["steps"] in ("sim", "read"): return min(rest, 1000)
    logs = sorted((RUNS / j["run"] / f"logs/asap7/{j['block']}/base").glob("[1-6]_*"), key=lambda p: p.stat().st_mtime)
    return 0.4 * rest if not first and logs and logs[-1].name.startswith("5_2") else rest


EARLY = int(os.environ.get("LAY_EARLY", 3))      # first phases (placement, clock tree) at the same time beside the layouts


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
                    known, said[j["run"]] = j["run"] in said, s
                    if s != "queued" and (known or s.startswith("run")): log(j["run"], s if s != "done" else "done: " + brief(j["run"]))
                    elif s == "queued" and (RUNS / j["run"] / "quick.done").exists() and known: log(j["run"], "first phase over")
            for j in jobs:
                if j.get("of") or state(j["run"]) != "done" or not layout_of(j).exists(): continue
                if not (JOBS / f"{j['run']}.check.json").exists(): check(argparse.Namespace(runs=[j["run"]], prio=82, mem=0, steps=""))
                if "test" in sims().get(j["block"], {}) and (RUNS / j["run"] / f"gates/{j['block']}_gl.v.gz").exists() and not (JOBS / f"{j['run']}.sim.json").exists(): sim(argparse.Namespace(runs=[j["run"]], what="sim", prio=70, mem=0))
            reading(jobs)
            going = [j for j in jobs if state(j["run"]).startswith("run")]
            first = lambda j: state(j["run"]) == "run:quick"
            promised = sum(owed(j, first(j), used.get("lay_" + j["run"], 0)) for j in going); room = free - RESERVE - promised
            short = lambda j: set(j["steps"].split()) <= SHORT_STEPS
            # The most important job waits for its memory. One job of a few minutes at a time may pass it, and borrows 60 % of what the running ones
            # have announced but do not use yet: they grow over an hour, not within minutes. Beside it one layout at a time does its first phase.
            # While a layout of the base die (prio 80 and more) waits for memory and fewer than two are being routed, first phases of less important
            # blocks do not start: they would take every piece of memory that becomes free.
            full, brief_one, early = False, any(short(j) for j in going), sum(first(j) for j in going) >= EARLY
            hold = lambda j: full and j["prio"] < 80 and sum("finish" in x["steps"].split() and not first(x) for x in going) < 2
            for j in sorted((j for j in jobs if state(j["run"]) == "queued"), key=lambda j: (-j["prio"], j["added"])):
                if sum(not first(x) for x in going) >= MOST: break
                if short(j) and brief_one: continue
                if j["steps"] in ("sim", "read"):                                # tests: one of each kind at a time beside the layouts, else they would never get their turn
                    if not any(x["steps"] == j["steps"] for x in going) and j["mem"] <= room + 0.6 * promised and all(state(x) == "done" for x in j["after"]): start(j); room -= j["mem"]; going.append(j)
                    continue
                ready = all(state(x) == "done" for x in j["after"]); wait_read = not read_first(j)
                if ready and wait_read and quick(j) and quick(j) <= room and not hold(j): start(j, first=True); room -= quick(j); going.append(j); continue
                if ready and not wait_read and not (full and not short(j)):
                    if j["mem"] <= room + 0.6 * promised * short(j): start(j); room -= j["mem"]; going.append(j); brief_one = brief_one or short(j); continue
                    full = full or not short(j)
                # not its turn yet: the first phase needs only the blocks inside
                q = quick(j)
                if q and not early and not hold(j) and q <= room + 0.6 * promised and all(state(x) == "done" for x in j["kv"].get("MACROS", "").split() if not is_path(x)):
                    start(j, first=True); room -= q; going.append(j); early = sum(first(x) for x in going) >= EARLY
        except (Exception, SystemExit) as e: print("queue:", repr(e), getattr(e, "filename", ""), flush=True)
        time.sleep(6)


def eco(a):
    """Hold repaired in a finished layout (flow/eco.tcl) as a run of its own, <run>_e1: same netlist of the synthesis, same places, same wires but for a few nets, some delay cells
    more. The run it is made from stays as it is. lay.py ends: the same way for supply straps that end too early (flow/strap_ends.tcl), lay.py straps: for upper
    rows that hang on the free end of M5 or for interior gaps in the supply grid of an HBF band (flow/strap_more.tcl).
    Neither supply repair moves cells or signal wires."""
    for run in a.runs:
        j = json.loads((JOBS / f"{run}.json").read_text()); old, new = layout_of(j).parent, f"{run}_e1"; w = RUNS / new; base = w / old.relative_to(RUNS / run)
        link_clock = a.what == "eco" and getattr(a, "link_clock", False)
        if link_clock and run != "hbf_link_dev_asap7_1000_RX_W168_cg_d19":
            sys.exit("--link-clock needs the original hbf_link_dev d19 layout")
        windows = getattr(a, "window", None)
        if windows:
            if j["block"] != "hbf_die_band": sys.exit("--window needs an HBF band with continuous M5 and M7 supply stripes")
            width, height = map(float, j["kv"].get("HARD", "1296 198.72").split())
            for left, bottom, right, top in windows:
                if not (0 <= left < right <= width and 0 <= bottom < top <= height):
                    sys.exit(f"strap window must lie inside the {width:g} by {height:g} um band")
        if state(run) != "done" or not layout_of(j).exists(): sys.exit(f"{run} is not finished")
        if (JOBS / f"{new}.json").exists(): sys.exit(f"{new} is there already")
        base.mkdir(parents=True); (w / f"logs/asap7/{j['block']}/base").mkdir(parents=True); shutil.copytree(RUNS / run / "src", w / "src"); shutil.copy(RUNS / run / "sources.json", w)      # its time says that this one is newer
        for f in ("1_1_yosys_canonicalize.rtlil", "1_2_yosys.v", "1_2_yosys.sdc", "1_synth.sdc", "6_final.odb", "6_final.sdc", *["6_final.spef"] * (a.what == "eco"), "6_final.v"): shutil.copy2(old / f, base / f)
        if a.what != "eco": shutil.copy2(RUNS / run / f"logs/asap7/{j['block']}/base/5_2_route.json", w / f"logs/asap7/{j['block']}/base")      # the wires stay, and what the router said of them
        # Repair flags apply to one invocation. A later hold repair must not swap the clocks again.
        j["kv"].pop("ECO_LINK_CLOCK", None)
        j["kv"].pop("ECO_HOLD", None)
        j["kv"].pop("STRAP_WINDOWS", None)
        if link_clock:
            script = Path("eco/hbf_link_dev_clock.tcl")
            (w / "src/flow/eco").mkdir(exist_ok=True)
            shutil.copy2(FLOW / script, w / "src/flow" / script)
            kv = dict(ECO_LINK_CLOCK="1")
        elif a.what == "eco":
            kv = dict(ECO_HOLD=a.hold)
        else:
            kv = dict(PWR_NETS_VOLTAGES="", GND_NETS_VOLTAGES="") if a.what == "straps" else {}
        if windows:
            # An older layout's source snapshot may only support top-edge repairs.
            shutil.copy2(FLOW / "strap_more.tcl", w / "src/flow/strap_more.tcl")
            kv["STRAP_WINDOWS"] = " ".join("{" + " ".join(map(str, box)) + "}" for box in windows)
        put(JOBS / f"{new}.json", j | dict(run=new, eco_of=run, steps=f"{a.what} abstract signoff gates picture", prio=a.prio, mem=a.mem or max(1000, j["mem"] * 4 // 5), added=time.time(), after=[], kv=j["kv"] | kv)); print(new)      # empty: without the flow's own estimate of the voltage drop (more than 9.3 GB for hbf_die_pins), the check has a better one


def newest(jobs):
    """The last version of every block; versions with other values of the same parameters (ODD 0, ODD 1) stand side by side. Older ones are replaced, nobody has to test them."""
    out, last = [], {}; made = lambda j: (RUNS / j["run"] / "sources.json").stat().st_mtime          # a redo does not make a run younger
    for j in sorted((j for j in jobs if not j.get("of") and (RUNS / j["run"] / "sources.json").exists() and ("finish" in j["steps"].split() or layout_of(j).exists())), key=made, reverse=True):
        w = j["kv"].get("PARAMS", "").split(); names, values = last.setdefault(j["block"], (w[::2], []))
        if w[::2] == names and w[1::2] not in values: values.append(w[1::2]); out.append(j)
    return out


def reading(jobs):
    """The step "read" for every layout whose synthesis is over; a run whose design was misread stops before its routing."""
    for j in newest(jobs):
        run, s = j["run"], state(j["run"]); f = rtlil(run, j["block"])
        if j["block"] not in sims() or not f.exists() or s.startswith("failed") or tested(run, j["block"]): continue
        logs = sorted((RUNS / run / f"logs/asap7/{j['block']}/base").glob("[1-6]_*"), key=lambda p: p.stat().st_mtime)
        if not (s == "done" or (RUNS / run / "quick.done").exists() or s.startswith("run") and logs and logs[-1].name[0] > "1"): continue      # still before or in the synthesis
        x = read_of(run, j["block"])
        if x and x["equal"] is False and s == "queued": (RUNS / run / "state").write_text("failed:misread:1\n"); log(run, "the synthesis reads the RTL differently from the simulator: " + ", ".join(d["name"] for d in x["differences"][:5]))
        r = state(run + ".read") if (JOBS / f"{run}.read.json").exists() else None
        if x is None and (r is None or r == "done"): sim(argparse.Namespace(runs=[run], what="read", prio=94, mem=0))          # never, or for another reading


def read_first(j):
    """May the whole layout start? Not before the step "read" has had its turn, for blocks that have a test for it. A bench that does not run holds nobody up; the judgement names it."""
    if j.get("of") or "finish" not in j["steps"].split() or j["block"] not in sims() or tested(j["run"], j["block"]): return True
    s = state(j["run"] + ".read") if (JOBS / f"{j['run']}.read.json").exists() else ""
    return read_of(j["run"], j["block"]) is not None or s.startswith("failed")


def drop_of(run):
    """Voltage drop of a finished block (flow/drop.tcl): worst loss in mV on both supplies together, down to the cells inside our hard macros; the
    power it was computed with; the macros whose power or drop nobody has measured yet."""
    p = RUNS / f"{run}.check/drop.json"
    if not p.exists() or not (JOBS / f"{run}.json").exists(): return None
    x = json.loads(p.read_text()); worst = x["VDD"]["worst_mv"] + x["VSS"]["worst_mv"]; open_ = set(x["macros_without_power"])
    for r in json.loads((JOBS / f"{run}.json").read_text())["kv"].get("MACROS", "").split():
        m, own = re.sub(r"_asap7_.*", "", Path(r).name), (None if is_path(r) else drop_of(Path(r).name))
        if own is None: open_.add(m)
        else: worst = max(worst, x["VDD"]["worst_at_macros_mv"].get(m, 0) + x["VSS"]["worst_at_macros_mv"].get(m, 0) + own[0])
    return round(worst, 2), x["power_mw"], sorted(open_)


def rows(run):
    m = re.match(r"(.+?)_asap7_(\d+)", run); base = RUNS / run / f"logs/asap7/{m[1] if m else '-'}/base"; d = {}
    writing = state(run) == "run:signoff"
    for p in (RUNS / run).glob("prove*.json"): d["proven"] = d.get("proven", True) and json.loads(p.read_text())["proven"]      # proofs of the checks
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
        # OpenROAD flushes in chunks. A split line may end in a partial number.
        if writing: t = t[:t.rfind("\n") + 1]
        for l in t.splitlines():
            w = l.split()
            if w[:1] == ["SIGNOFF"]: d[f"{w[4]}_{c}"] = float(w[5])
            elif "fmax" in w and w[-1] != "inf": d[f"fmax_{c}"] = min(d.get(f"fmax_{c}", 10**6), round(float(w[-1])))
            elif w[:1] == ["POWER"]: mode = w[1]
            elif w[:1] == ["Total"] and c == "TT": d[f"power_{mode}_mw"] = round(float(w[4]) * 1000, 2)
    if "power_busy_mw_TT" in d and (not writing or "power_idle_mw_TT" in d):
        d["power_busy_mw"], d["power_idle_mw"] = d["power_busy_mw_TT"], d["power_idle_mw_TT"]      # with our hard macros; the table above has them as 0
    if drop_of(run): d["drop_mv"], d["drop_with_mw"], d["drop_without_macros"] = drop_of(run)
    for w in (RUNS / run, RUNS / f"{run}.check"):
        if (w / "drc.json").exists(): x = json.loads((w / "drc.json").read_text()); d["klayout"], d["klayout_wires"] = x["violations"], x.get("wires", "?")
        if (w / "connect.json").exists(): x = json.loads((w / "connect.json").read_text()); d["connect"] = "clean" if x["clean"] else "FAULTS " + str(x["faults"] or "in the supplies or vias")
        for k, n in (("rtl", "equal_to_rtl"), ("lec", "formal")):
            if (w / f"{k}.json").exists(): x = json.loads((w / f"{k}.json").read_text()); d[n] = f"{'equal' if x['equal'] else 'NOT EQUAL' if x['equal'] is False else 'undecided'} in {x['compared_functions']} functions, {sum(f['found'] for f in x['faults'])} of {len(x['faults'])} planted faults seen"
        if (w / "sides.json").exists(): d["pins_wrong"] = json.loads((w / "sides.json").read_text())["wrong"]
    for w in (RUNS / run / "read.json", RUNS / f"{run}.read" / "read.json"):
        if w.exists(): x = json.loads(w.read_text()); d["read"] = f"{dict([(True, 'equal'), (False, 'DIFFERENT'), (None, 'undecided')])[x['equal']]}, {x['registers']} registers at {x['clocks']:,} clocks, {x['passed']} of {x['tests']} tests"
    for w in (RUNS / run / "sim.json", RUNS / f"{run}.sim" / "sim.json"):
        if w.exists(): x = json.loads(w.read_text()); d["netlist_tests"] = f"{x['passed']} of {x['tests']} passed{', ' + ', '.join(n.split('.')[-1] for n in x['fail_with_the_rtl_too']) + ' fails with the RTL too' if x.get('fail_with_the_rtl_too') else ''}"
    return d


SHORT = ("cells", "macros", "die_um2", "route_drc", "wire_mm", "fmax_TT", "fmax_SS", "fmax_FF", "fmax_mhz_TT", "fmax_mhz_SS", "fmax_mhz_FF", "setup_wns_ps_TT",
         "hold_reg_wns_ps_TT", "hold_reg_wns_ps_SS", "hold_reg_wns_ps_FF", "slew_violations_TT", "cap_violations_TT", "power_busy_mw", "strict_fmax_mhz_TT", "strict_fmax_mhz_SS", "strict_hold_reg_ps_TT", "strict_hold_reg_ps_SS", "strict_hold_reg_ps_FF", "drop_mv", "klayout", "klayout_wires", "connect", "pins_wrong", "read", "equal_to_rtl", "formal", "netlist_tests", "proven")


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
    x.add_argument("--after", default=""); x.add_argument("--src", default=str(SRC)); x.add_argument("--fresh", action="store_true"); x.add_argument("--tag", default="")
    x = q.add_parser("size"); x.add_argument("area", type=float); x.add_argument("util", type=float); x.add_argument("ratio", type=float, nargs="?", default=1.0)
    x = q.add_parser("status"); x.add_argument("text", nargs="?", default="")
    for n in ("show", "wait", "stop"): x = q.add_parser(n); x.add_argument("runs", nargs="+"); x.add_argument("--max", type=float, default=540)
    x = q.add_parser("redo"); x.add_argument("runs", nargs="+"); x.add_argument("--steps", default="signoff"); x.add_argument("--prio", type=int, default=85); x.add_argument("--mem", type=int, default=0)
    x = q.add_parser("check"); x.add_argument("runs", nargs="+"); x.add_argument("--steps", default=""); x.add_argument("--prio", type=int, default=82); x.add_argument("--mem", type=int, default=0)
    for n, r in (("sim", 70), ("read", 94)): x = q.add_parser(n); x.add_argument("runs", nargs="+"); x.add_argument("--prio", type=int, default=r); x.add_argument("--mem", type=int, default=0)
    x = q.add_parser("tidy"); x.add_argument("runs", nargs="+"); x = q.add_parser("again"); x.add_argument("runs", nargs="+"); x.add_argument("--src", default="")
    for n in ("eco", "ends", "straps"):
        x = q.add_parser(n); x.add_argument("runs", nargs="+"); x.add_argument("--prio", type=int, default=92); x.add_argument("--mem", type=int, default=0)
        repair = x.add_mutually_exclusive_group() if n == "eco" else x
        repair.add_argument("--hold", default="6")
        if n == "straps": x.add_argument("--window", nargs=4, type=float, action="append", metavar=("LEFT", "BOTTOM", "RIGHT", "TOP"), help="interior M6 straps in an HBF band, in um")
        if n == "eco": repair.add_argument("--link-clock", action="store_true", help="reassign the two crossed FIFO clocks in hbf_link_dev d19")
    q.add_parser("stale"); q.add_parser("daemon"); x = q.add_parser("quick"); x.add_argument("text", nargs="?", default="")
    a = p.parse_args()
    if a.what == "size": print(*outline(a.area, a.util, a.ratio))
    elif a.what == "stop":
        for r in a.runs: print(docker("kill", "lay_" + r).stderr.strip() or "stopped", r); (RUNS / r / "state").write_text("failed:stopped:0\n")
    elif a.what == "quick": subprocess.run([sys.executable, str(FLOW / "quick.py"), a.text])
    else: dict(add=add, again=again, redo=redo, tidy=tidy, eco=eco, ends=eco, straps=eco, check=check, sim=sim, read=sim, status=status, show=show, wait=wait, stale=stale, daemon=lambda a: daemon())[a.what](a)
