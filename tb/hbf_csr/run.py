#!/usr/bin/env python3
"""Build and run one group of tests of hbf_route, hbf_csr and hbf_log with Verilator + cocotb.

  python tb/hbf_csr/run.py regs  PL_LG=4      every register, over the main band and the sideband
  python tb/hbf_csr/run.py cmd   PL_LG=4      every ADMIN command with every answer it can give, jobs, resets, stop
  python tb/hbf_csr/run.py route PL_LG=4      flash and other commands mixed: order, all answers, EN, heat, lost link
  python tb/hbf_csr/run.py log   PL_LG=4      events from all sources, logs, snapshots, counters, interrupt
  python tb/hbf_csr/run.py all   PL_LG=4      everything at the same time
  python tb/hbf_csr/run.py tmr                the timers: registers to cycles, every unit and speed grade
  ... MGT=1                                   hbf_mgt as a whole in place of its parts, only the heat is set by hand; MGT=2: with hbf_therm
  python tb/hbf_csr/run.py regs,cmd PL_LG=4   several groups with one build
  python tb/hbf_csr/run.py sizes              geometries that do not fit are refused when the design is put together
  python tb/hbf_csr/run.py stale              results that were made from other files than those of today

  CASE=<regular expression>   only the tests with matching names
  SEED=<number>               or <first>-<last>, one run after the other
  KEEP=1                      use the simulator that is there if its sources are the same; BUILD_ONLY=1 build it and stop
  PLUS=<plusargs>             handed to the simulator, see mutate.py
  PAIR=1                      with MGT: the bench looks into the RTL beside the netlist (lay/flow/gate_test.py --pair)
  SHADOW=<files>              finished netlists beside their RTL, every output compared in every cycle (lay/host/shadow.py)

What passed and failed is kept in results/hbf_csr_tests.json, for the last run of every command. Not kept: single tests (CASE) with
one seed, and runs with PLUS.
"""
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parent.parent.parent
HERE = Path(__file__).resolve().parent
KINDS = ("regs", "cmd", "route", "log", "all", "tmr", "sizes")
RTL = ["hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg", "hbf_rr", "hbf_fifo", "hbf_csr_job", "hbf_csr_regs", "hbf_csr_tmr", "hbf_csr",
       "hbf_tap", "hbf_adm_rt", "hbf_route_ord", "hbf_route_join", "hbf_route", "hbf_log"]
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME",
        "-Wno-MULTIDRIVEN"]                     # the bench moves the time of hbf_log forward (test wrap)
# does it fit? At most 32 zones and 2**13 blocks of the host in a channel
SIZES = {"hbf_csr": [("PL_LG=7 LB_W=6 BLK_LG=10 ZB_LG=1", True), ("PL_LG=8 LB_W=5 BLK_LG=10 ZB_LG=1", True), ("PL_LG=4 LB_W=3 BLK_LG=4 ZB_LG=1", True),
                     ("PL_LG=8 LB_W=6 BLK_LG=10 ZB_LG=1", False), ("PL_LG=8 LB_W=6 BLK_LG=9 ZB_LG=1", False),
                     ("PL_LG=7 LB_W=6 BLK_LG=10 ZB_LG=0", False), ("PL_LG=4 LB_W=3 BLK_LG=4 ZB_LG=4", False)],
         "hbf_log": [("PL_LG=7 LB_W=6 BLK_LG=10", True), ("PL_LG=8 LB_W=5 BLK_LG=10", True), ("PL_LG=4 LB_W=3 BLK_LG=4", True),
                     ("PL_LG=8 LB_W=6 BLK_LG=10", False), ("PL_LG=8 LB_W=6 BLK_LG=9", False), ("PL_LG=7 LB_W=6 BLK_LG=11", False)]}


SHADOW = os.environ.get("SHADOW", "").split()
MGT = next((a[4:] for a in sys.argv if a.startswith("MGT=")), "")


def sources(top):
    if top == "hbf_csr_tmr":
        return [ROOT / "rtl/hbf/hbf_csr_tmr.sv"]
    whole = {"": [], "1": ["hbf_way", "hbf_mgt"], "2": ["hbf_way", "hbf_therm", "hbf_mgt"]}[MGT]
    return [ROOT / f"rtl/hbf/{f}.sv" for f in RTL + whole] + [ROOT / "rtl/ram_1r1w.sv", HERE / "tb_hbf_csr.sv", *map(Path, SHADOW)]


def digest(files):
    """Of the text; for SystemVerilog without comments and white space, so that a clearer comment asks for no new run."""
    text = [f.read_text() if f.suffix == ".py" else " ".join(re.sub(r"//.*", "", f.read_text()).split()) for f in files]
    return hashlib.sha256("".join(text).encode()).hexdigest()[:8]


def made_from(kind):
    if kind == "sizes":
        return digest(sources("tb_hbf_csr") + [Path(__file__)])
    top = "hbf_csr_tmr" if kind == "tmr" else "tb_hbf_csr"
    return digest(sources(top) + [HERE / f"{f}.py" for f in ("bench", "ref", "spec_regs", f"test_{kind}")])


def results(xml):
    """{test: passed, failed or skipped}, simulated ns"""
    tests, ns = {}, 0
    for t in ElementTree.parse(xml).iter("testcase"):
        tests[t.get("name")] = next((s for tag, s in (("failure", "failed"), ("error", "failed"), ("skipped", "skipped"))
                                     if t.find(tag) is not None), "passed")
        ns += sum(float(p.get("value")) for p in t.iter("property") if p.get("name") == "sim_time_duration")
    return tests, ns


def command():
    return " ".join([f"{k}={os.environ[k]}" for k in ("SEED", "CASE") if k in os.environ] + ["python", "tb/hbf_csr/run.py", *sys.argv[1:]])


def keep(row):
    with open(ROOT / "results/hbf_csr_tests.json", "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        rows = json.loads(f.read() or "{}")
        rows[command()] = row
        f.truncate(0)
        f.write("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n")


def sizes():
    """Every geometry of SIZES through the simulator's front end: it has to stop with the message of the module, or to say nothing."""
    passed, failed = 0, []
    for top, rows in SIZES.items():
        for words, fits in rows:
            p = subprocess.run(["verilator", "--lint-only", *WARN, "--top-module", top, *(f"-G{w}" for w in words.split()),
                                *map(str, sources("tb_hbf_csr")[:-2])], capture_output=True, text=True)
            good = p.returncode == 0 if fits else p.returncode != 0 and f"{top}: " in p.stderr
            print("ok    " if good else "FAILED", top, words, "fits" if fits else "refused")
            passed += good
            failed += [] if good else [f"{top} {words}"]
    keep({"passed": passed, "failed": failed, "sources": made_from("sizes"), "simulated_ns": 0})
    sys.exit(bool(failed))


def stale():
    global MGT
    for cmd, row in json.loads((ROOT / "results/hbf_csr_tests.json").read_text()).items():
        words = cmd.split()
        MGT = next((w[4:] for w in words if w.startswith("MGT=")), "")
        if row.get("sources") != made_from(words[words.index("tb/hbf_csr/run.py") + 1]):
            print("to be repeated:", cmd)


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    if kind == "stale":
        return stale()
    if "," in kind:                             # one after the other, with the same simulator
        sys.exit(max(subprocess.call([sys.executable, __file__, k, *sys.argv[2:]], env=os.environ | {"KEEP": "1"}) for k in kind.split(",")))
    assert kind in KINDS, kind
    if kind == "sizes":
        return sizes()
    top = "hbf_csr_tmr" if kind == "tmr" else "tb_hbf_csr"
    tag = "_".join([top.removeprefix("tb_")] + [f"{k}{v}" for k, v in sorted(params.items())])
    params.pop("MGT", None)
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_csr")) / tag
    build.mkdir(parents=True, exist_ok=True)
    lock = open(build / "lock", "w")            # a second run in the same folder waits
    fcntl.flock(lock, fcntl.LOCK_EX)
    r = get_runner("verilator")
    vlt = build / "public.vlt"                  # only the bench itself is visible to Python
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{top}" -var "*"\n')
    commands = r._build_command
    jobs = os.environ.get("JOBS")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                                 for i, a in enumerate(c)] for c in commands()]
    hdl, stamp = digest(sources(top)), build / "sources"
    if not (os.environ.get("KEEP") and stamp.exists() and stamp.read_text() == hdl):
        stamp.unlink(missing_ok=True)
        # registers without reset start with random contents, as on silicon
        r.build(sources=sources(top), hdl_toplevel=top, build_dir=build, parameters={k: int(v) for k, v in params.items()},
                defines={"": {}, "1": {"MGT": 1, "HEAT": 1}, "2": {"MGT": 1}}[MGT] | ({"PAIR": 1} if os.environ.get("PAIR") else {}),
                build_args=WARN + ["--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique",
                                   "-CFLAGS", os.environ.get("SIM_OPT", "-O1")], always=True)
        stamp.write_text(hdl)
    if os.environ.get("BUILD_ONLY"):
        return
    sys.path.insert(1, str(HERE))
    env = {"HBF_PARAMS": ",".join(f"{k}={v}" for k, v in params.items()), "TRACE": str(build / "trace.txt"), "HBF_HEAT": "1" if MGT == "2" else ""}
    seeds = [int(s) for s in os.environ.get("SEED", "1").split("-")]
    plus = [f"+trace={build}/trace.txt", f"+verilator+rand+reset+{0 if SHADOW else 2}"] + os.environ.get("PLUS", "").split()
    passed, failed, total = 0, [], 0
    for seed in range(seeds[0], seeds[-1] + 1):
        xml = build / f"{kind}.xml"
        xml.unlink(missing_ok=True)
        r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=f"test_{kind}", build_dir=build, extra_env=env, seed=seed,
               test_filter=os.environ.get("CASE"), results_xml=str(xml), plusargs=plus + [f"+verilator+seed+{seed}"])
        tests, ns = results(xml)
        passed, total = passed + sum(s == "passed" for s in tests.values()), total + ns
        failed += [f"{t}, seed {seed}" for t, s in tests.items() if s == "failed"]
    if not os.environ.get("PLUS") and not SHADOW and (not os.environ.get("CASE") or len(seeds) > 1):
        keep({"passed": passed, "failed": failed, "sources": made_from(kind), "simulated_ns": round(total)})
    sys.exit(passed == 0 or bool(failed))


if __name__ == "__main__":
    main()
