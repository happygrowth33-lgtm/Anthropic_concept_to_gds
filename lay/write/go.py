#!/usr/bin/env python3
"""Layout of the write path and the block management (key: write). One command repeats everything that is out of date:

  go.py sync              own copy of the RTL (lay/rtl_write) = repository + patches/*.patch
  go.py synth [unit ...]  every logic unit by itself, synthesis only: area and clock limit
  go.py macros [unit ..]  the hard macros of the write path: layout, model, sign-off, netlist for the simulator, picture
  go.py cores [core ...]  the level-2 cores: hbf_blk, hbf_wr_ctl, hbf_dat; those that use a macro wait for its run
  go.py all               sync, macros, cores: everything that is out of date, in the right order
  go.py cores --early ..  do not wait for the macros inside: placement and clock tree with their models in early/ (made from the global routing of an
                          earlier version, try.py <run> make do-generate_abstract ABSTRACT_SOURCE=5_1_grt); the pins of the macros stand in flow/<macro>_pins.tcl
  go.py cores --keep ..   only settings of the steps to come have changed: the finished steps of a stopped run stay
  go.py swap [core ...]   the finished macros into the cores that were begun with --early; only then their second phase (routing) starts
  go.py gates [core ...]  the tests of the write path or of the block management on the finished netlists, at full size, with three planted faults
                          --synth: on the netlists of the synthesis, as soon as the first phase of a layout is over
  go.py table             what the synthesis has given
  go.py status            what is there, one line per run

A run is added only if its sources, its files in flow/ or its settings have changed since it was made (--force: always).
"""
import argparse, gzip, hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path

S = Path(__file__).resolve().parents[2]; M = Path(os.environ.get("REPO", S if (S / "rtl/hbf").is_dir() else "this repository"))
HERE, LAY, RTL = S / "lay/write", S / "lay", S / "lay/rtl_write"
sys.path.insert(0, str(LAY / "flow"))
import lay  # noqa: E402  the queue

h = lambda *n: [f"rtl/hbf/{x}.sv" for x in n]
PK = h("hbf_pkg", "hbf_mgt_pkg", "hbf_wr_pkg")
BCH = ["rtl/hbf_ecc/bch_code_pkg.sv", "rtl/hbf_ecc/bch_enc.sv"]
UNITS = {                                        # logic units and the files they need
    "hbf_wr_in": PK + h("hbf_fifo", "hbf_rr", "hbf_wr_in"),
    "hbf_wr_dir": PK + h("hbf_fifo", "hbf_rr", "hbf_wr_dir"),
    "hbf_wr_ans": PK + h("hbf_fifo", "hbf_rr", "hbf_wr_ans"),
    "hbf_wr_pln": PK + h("hbf_rr", "hbf_wr_pln"),
    "hbf_wr_fw": PK + h("hbf_wr_fw"),
    "hbf_wr_ld": PK + BCH + h("hbf_fifo", "hbf_scr", "hbf_wr_ld"),
    "hbf_blk_eng": PK[:2] + h("hbf_fifo", "hbf_rr", "hbf_blk_eng"),
    "hbf_blk_look": PK[:2] + h("hbf_fifo", "hbf_rr", "hbf_blk_look"),
    "hbf_blk_rdc": PK[:2] + h("hbf_fifo", "hbf_blk_rdc"),
}
PS = 900
TAG = {"hbf_wr_dir": "v4", "hbf_blk": "v4", "hbf_wr_ctl": "v3", "hbf_dat": "v4"}       # version of the layouts: the last ones stay until the new ones are done
# hard macros: outline, peak memory in MB. No IO_LATENCY anywhere: flow/hbf_wr_cores_pre_cts.tcl takes the real tree
MACROS = {
    "hbf_wr_dir": ("130.896 70.2", 1200),
}

# level-2 cores: files, macros of ours in them, peak memory in MB
CORES = {
    "hbf_blk": (PK[:2] + h("hbf_fifo", "hbf_rr", "hbf_blk_ram", "hbf_blk_rdc", "hbf_blk_look", "hbf_blk_eng", "hbf_blk_core", "hbf_blk"), [], 1500),
    "hbf_wr_ctl": (PK + h("hbf_fifo", "hbf_rr", "hbf_wr_in", "hbf_wr_ans", "hbf_wr_ctl"), ["hbf_wr_dir"], 1500),
    "hbf_dat": (PK + BCH + h("hbf_boot_pkg", "hbf_fifo", "hbf_rr", "hbf_scr", "hbf_way", "hbf_wr_pln", "hbf_wr_ld", "hbf_wr_fw", "hbf_wr_dat", "hbf_cmd",
                             "hbf_boot_dat", "hbf_dat"), [], 2200),
}
CORE_PS = 1000


# parts of hbf_dat that others write, from their copies of the RTL
OTHERS = {"rtl/hbf/hbf_cmd.sv": [LAY / "rtl_host/rtl/hbf/hbf_cmd.sv"], "rtl/hbf/hbf_way.sv": [LAY / "chan/rtl/hbf_way.sv"],
          "rtl/hbf/hbf_boot_dat.sv": [LAY / "rtl_host/rtl/hbf/hbf_boot_dat.sv"], "rtl/hbf/hbf_boot_pkg.sv": [LAY / "rtl_host/rtl/hbf/hbf_boot_pkg.sv"]}


def sync(a):
    """Copy of the repository with our patches on top and the files of OTHERS; a patch that does not fit any more stops everything. Files
    that stay the same keep their time, so that make only repeats what has changed."""
    tmp = HERE / "sync"
    if tmp.exists(): shutil.rmtree(tmp)
    skip = shutil.ignore_patterns("__pycache__", "*.pyc")
    for d in ("rtl", "tb", "third_party"): shutil.copytree(M / d, tmp / d, ignore=skip)
    base = HERE / "base.new"; shutil.rmtree(base, ignore_errors=True)
    for f in sorted({l.split("/", 1)[1].strip() for p in (HERE / "patches").glob("*.patch") for l in p.read_text().splitlines() if l.startswith("--- a/")}):
        if (tmp / f).exists(): (base / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(tmp / f, base / f)
    for p in sorted((HERE / "patches").glob("*.patch")):
        subprocess.run(["patch", "-p1", "--no-backup-if-mismatch", "-s", "-d", str(tmp), "-i", str(p)], check=True)
        print("patched:", p.name)
    for f, where in OTHERS.items():
        src = next(w for w in where if w.exists()); name = Path(f).stem
        # a file with several modules in which the one we use is the same as before: we keep ours, the layout stays valid
        mod = lambda p: re.search(rf"^module {name}\b.*?^endmodule", p.read_text(), re.M | re.S) if p.exists() else None
        ours, new = mod(RTL / f), mod(src); keep = ours and new and ours[0] == new[0]
        shutil.copy2(RTL / f if keep else src, tmp / f); print("same module:" if keep else "from:", src)
    new = {f.relative_to(tmp) for f in tmp.rglob("*") if f.is_file()}
    for d in ("rtl", "tb", "third_party"):
        for f in [f for f in (RTL / d).rglob("*") if f.is_file() and "__pycache__" not in f.parts]:
            if f.relative_to(RTL) not in new: f.unlink(); print("gone:", f.relative_to(RTL))
    for f in sorted(new):
        if (RTL / f).exists() and (RTL / f).read_bytes() == (tmp / f).read_bytes(): continue
        (RTL / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(tmp / f, RTL / f); print("new:", f)
    shutil.rmtree(tmp); shutil.rmtree(HERE / "base", ignore_errors=True); base.rename(HERE / "base")      # for mkpatch.sh


def add(block, ps, kv, steps, prio, mem, tag="", force=False, after=(), early=""):
    """Queue a run unless one with the same sources and settings is there. early: folders of the models to begin with, in place of MACROS."""
    run = lay.name_of(block, ps, kv, tag); work = lay.RUNS / run; job = lay.JOBS / f"{run}.json"
    new = {f: hashlib.sha256((RTL / f).read_bytes()).hexdigest() for f in kv["FILES"].split()}
    own = [p for g in (f"{block}[._]*", "hbf_wr_cores*") for p in (LAY / "flow").glob(g) if p.is_file()] + [p for p in (LAY / f"flow/pins/{block}.txt",) if p.exists()]
    new |= {f"flow/{p.name}": hashlib.sha256(p.read_bytes()).hexdigest() for p in own}
    stamp = dict(files=new, kv=kv, steps=steps, ps=ps)
    f = work / "stamp.json"
    s = lay.state(run)
    if not force and f.exists() and json.loads(f.read_text()) == stamp and not s.startswith("failed"):
        print("up to date:", run, s); return run
    if s.startswith("run"): print("running:", run); return run
    subprocess.run([sys.executable, str(LAY / "flow/lay.py"), "add", block, str(ps), *[f"{k}={v}" for k, v in (kv | (dict(MACROS=early) if early else {})).items()], "--steps", steps,
                    "--prio", str(prio), "--mem", str(mem), "--src", str(RTL), "--after", ",".join(after), *(["--tag", tag] if tag else []), *(["--fresh"] if force else [])], check=True)
    f.write_text(json.dumps(stamp, indent=1))
    if KEEP and list(work.glob("results/asap7/*/base/4_cts.odb")):
        first = min(p.stat().st_mtime for p in work.glob("results/asap7/*/base/1_*")) - 60       # make compares times
        for p in (work / "src").rglob("*"): os.utime(p, (first, first))
        (work / "quick.done").touch()
    return run


def synth(a):
    for u in a.units or UNITS:
        add(u, PS, dict(FILES=" ".join(UNITS[u]), GATE="1"), "synth", 80, 700, "syn", a.force)


def macro_kv(b):
    return dict(FILES=" ".join(UNITS[b]), GATE="1", HARD=MACROS[b][0])


def macros(a):
    for b in a.units or MACROS: add(b, PS, macro_kv(b), "finish abstract signoff gates picture", 91, MACROS[b][1], TAG[b], a.force)


def cores(a):
    for b in a.units or CORES:
        files, inside, mem = CORES[b]
        kv = dict(FILES=" ".join(files), GATE="1", RAMS=str(HERE / "rams"), CORES="2")
        if inside: kv["MACROS"] = " ".join(run_of(m) for m in inside)
        early = a.early and any(lay.state(run_of(m)) != "done" for m in inside)
        # "<core>.swap" is no run: the second phase waits until swap() takes it out
        add(b, CORE_PS, kv, "finish abstract signoff gates picture", a.prio or 90, mem, TAG[b], a.force, [b + ".swap"] if early else [],
            " ".join(str(HERE / f"early/{m}_asap7_early") for m in inside) if early else "")


def swap(a):
    pins = lambda f: {n: re.findall(r"LAYER \S+ ;\s+RECT [^;]*;", t) for n, t in re.findall(r"PIN (\S+)(.*?)END \1", f.read_text(), re.S)}
    for b in a.units or CORES:
        p = lay.JOBS / f"{run_of(b)}.json"; j = json.loads(p.read_text()); now = [run_of(m) for m in CORES[b][1]]
        if b + ".swap" not in j["after"]: continue
        if any(lay.state(r) != "done" for r in now): print("not finished:", b, [(r, lay.state(r)) for r in now]); continue
        for e, r, m in zip(j["kv"]["MACROS"].split(), now, CORES[b][1]):
            for x in (".lef", "_typ.lib"):
                f = f"results/asap7/{m}/base/{m}{x}"; old = (Path(e) / f).stat()
                if x == ".lef" and pins(Path(e) / f) != pins(lay.RUNS / r / f): sys.exit(f"{r} has other pins than {e}")
                os.utime(lay.RUNS / r / f, ns=(old.st_atime_ns, old.st_mtime_ns))      # make would begin again with the synthesis if they were newer
        p.write_text(json.dumps(j | dict(kv=j["kv"] | dict(MACROS=" ".join(now)), after=now), indent=1)); print("goes on with", *now, ":", run_of(b))


# Tests of the benches that fit the full size (the others count on fewer planes than pages that may wait) and are short enough for a netlist
WR = "one_page|singles|fields|twice|skipped|limit$|limit_small|erase_fails|no_block_now|same_id|one_id|port_blocked|many_commands|look$|taken_away|given_up|flushed|reset"
BLK = "first_steps|read_too_often_too_late|write_path_out_of_order|limit_lowered"
GATES = {
    # each of them needs 0.5 to 1.3 million cycles at this size, because the tables of 131,072 blocks are filled first
    "hbf_blk": (["hbf_blk"], f"tb/hbf_blk/run.py blk PL_LG=7 BLK_LG=10 LB_W=6 SPARES=4 CASE={BLK}"),
    "hbf_wr_ctl": (["hbf_wr_ctl", "hbf_wr_dir"], f"tb/hbf_wr/run.py write PL_LG=7 BLK_LG=10 LB_W=6 CASE={WR}"),
    "hbf_dat": (["hbf_dat"], f"tb/hbf_wr/run.py write PL_LG=7 BLK_LG=10 LB_W=6 DAT=1 CASE={WR}"),
}


def run_of(b):
    if b in MACROS: return lay.name_of(b, PS, macro_kv(b), TAG[b])
    return lay.name_of(b, CORE_PS, dict(GATE="1"), TAG[b])


def synth_home(runs, blocks):
    """The netlists of the synthesis in a folder that looks like lay/ to gate_test.py."""
    home = HERE / "synth/lay"; [(home / d).mkdir(parents=True, exist_ok=True) for d in ("runs", "jobs")]
    if not (home.parent / "eda").exists(): (home.parent / "eda").symlink_to(S / "eda")
    for r, b in zip(runs, blocks):
        w, j = home / "runs" / r, json.loads((lay.JOBS / f"{r}.json").read_text()); shutil.rmtree(w, ignore_errors=True); w.mkdir()
        (w / "src").symlink_to(lay.RUNS / r / "src"); shutil.copy2(lay.RUNS / r / "sources.json", w); shutil.copy2(lay.JOBS / f"{r}.json", home / "jobs"); m = []
        for x in j["kv"].get("MACROS", "").split():
            q = Path(x) if Path(x).is_absolute() else lay.RUNS / x; m += ["-v", f"{q}:/macros/{re.sub(r'_asap7_.*', '', q.name)}:ro"]
        if j["kv"].get("RAMS"): m += ["-v", f"{j['kv']['RAMS']}:/rams:ro"]
        subprocess.run(["docker", "run", "--rm", "--name", "write_gates", "--memory", "1500m", "--cpu-shares", "16384", "-v", f"{lay.RUNS / r}/results:/work/results:ro", "-v", f"{w}:/work", "-v", f"{LAY}/flow:/proj/flow:ro", *m,
                        "-e", "NODE=asap7", "-e", f"BLOCK={b}", "-e", f"MACROS={' '.join(CORES[b][1] if b in CORES else [])}", lay.IMAGE,
                        "bash", "-c", "sed 's/6_final.v/1_2_yosys.v/' /proj/flow/gates_in.sh | bash"], check=True)
    return home


def gates(a):
    """One after the other. A test that has passed is not repeated as long as the netlists are the same."""
    quick = dict(JOBS="1", MAKEFLAGS="OPT_FAST=-O1 OPT_SLOW=-O0 OPT_GLOBAL=-O1")          # as "lay.py sim": the compiler takes longer than the tests
    for b in a.units or GATES:
        if a.synth:
            inside, test = GATES[b]; runs = [run_of(x) for x in inside]; tree = S / f"build/lay_write/synth_{b}"
            r = subprocess.run([sys.executable, str(LAY / "flow/gate_test.py"), *runs, "--src", str(RTL), "--pair", "--tree", str(tree), "--", *test.split()],
                               env=os.environ | quick | dict(LAY_HOME=str(synth_home(runs, inside))), stdout=open(HERE / f"gates_synth_{b}.log", "w"), stderr=subprocess.STDOUT)
            print(b, "exit", r.returncode, "see", HERE / f"gates_synth_{b}.log"); continue
        inside, test = GATES[b]; runs = [run_of(x) for x in inside]; tree = S / "build/lay_sign" / "+".join(inside); f = tree / "gate_tests.json"
        if any(lay.state(x) != "done" for x in runs): print("not finished:", b, [(x, lay.state(x)) for x in runs]); continue
        now = {x: hashlib.sha256(gzip.open(lay.RUNS / x / f"gates/{y}_gl.v.gz").read()).hexdigest()[:12] for x, y in zip(runs, inside)}
        if not a.force and f.exists():
            old = json.loads(f.read_text())
            if old["netlists"] == now and old["returncode"] == 0 and old["test"] == test: print("passed before:", b, f"{old['passed']} of {old['tests']}"); continue
        r = subprocess.run([sys.executable, str(LAY / "flow/gate_test.py"), *runs, "--src", str(RTL), "--pair", "--faults", "3", "--tree", str(tree), "--", *test.split()],
                           env=os.environ | quick, stdout=open(HERE / f"gates_{b}.log", "w"), stderr=subprocess.STDOUT)
        print(b, "exit", r.returncode, "see", HERE / f"gates_{b}.log"); shutil.rmtree(tree / "build", ignore_errors=True)


def everything(a):
    sync(a); a.units = []; macros(a); cores(a)


def numbers(run):
    """Area, cells, flip-flops and the limit after synthesis, without wires; the slowest path that is not a reset."""
    m = re.match(r"(.+?)_asap7_(\d+)", run); w = lay.RUNS / run
    stat = (w / f"reports/asap7/{m[1]}/base/synth_stat.txt").read_text(); sta = (w / "synth_sta.txt").read_text()
    area = float(re.search(r"Chip area for (?:top )?module .*?: ([\d.]+)", stat)[1]); seq = re.search(r"sequential elements: ([\d.]+)", stat)
    cells = re.search(r"(\d+)\s+[\d.E+]+\s+cells", stat) or re.search(r"Number of cells:\s+(\d+)", stat)
    per = [float(x) for x in re.findall(r"period_min = ([\d.]+)", sta)]
    paths = re.findall(r"Startpoint: (\S+)\s+\(([^)]*)\).*?Endpoint: (\S+)\s+\(([^)]*)\).*?Path Group: (\S+).*?([-\d.]+)\s+slack", sta, re.S)
    worst = sorted((p for p in paths if p[4] != "asynchronous"), key=lambda p: float(p[5]))
    return dict(area=area, seq=float(seq[1]) if seq else 0, cells=int(cells[1]) if cells else 0, min_ps=per, worst=[f"{p[0]} -> {p[2]} ({p[5]})" for p in worst])


def table(a):
    for u in a.units or UNITS:
        run = lay.name_of(u, PS, dict(GATE="1"), "syn")
        if lay.state(run) == "done":
            n = numbers(run); print(f"{u:14} {n['area']:8.0f} um2 (ff {n['seq']:6.0f}) {n['cells']:6} cells  min {n['min_ps']}  {'; '.join(n['worst'])}")
        else: print(u, lay.state(run))


def status(a):
    subprocess.run([sys.executable, str(LAY / "flow/lay.py"), "status", "hbf_wr"]); subprocess.run([sys.executable, str(LAY / "flow/lay.py"), "status", "hbf_blk"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); q = p.add_subparsers(dest="what", required=True)
    for n in ("all", "sync", "synth", "macros", "cores", "swap", "gates", "table", "status"):
        x = q.add_parser(n); x.add_argument("units", nargs="*"); x.add_argument("--force", action="store_true"); x.add_argument("--early", action="store_true"); x.add_argument("--keep", action="store_true"); x.add_argument("--prio", type=int, default=0); x.add_argument("--synth", action="store_true")
    a = p.parse_args(); KEEP = "keep" in a and a.keep; dict(all=everything, sync=sync, synth=synth, macros=macros, cores=cores, swap=swap, gates=gates, table=table, status=status)[a.what](a)
