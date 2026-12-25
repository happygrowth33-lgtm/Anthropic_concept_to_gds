#!/usr/bin/env python3
"""Build and run the tests of the die level of the HBF base die with Verilator + cocotb.

  python tb/hbf_die/run.py func  NCH=3        function, with small stand-ins for the link core and the flash channel
  python tb/hbf_die/run.py link  NCH=2        what needs the real link core (rtl/link and the open core below it)
  python tb/hbf_die/run.py list               names of the tests

  TESTCASE=<name>,...         some tests only
  SEED=<n> or <a>-<b>         other random numbers, one run after the other
  REUSE=1                     run what was built before
  BUILD_ONLY=1                build and stop
  PLUS=<plusargs>             handed to the simulator, see mutate.py
  MODULE=<python module>      other tests, for a look at something; TESTCASE names them
  TRACE=1                     waveforms in <build>/<test>.vcd (a build of its own, without the wide data)
  ADAPTER=<folder>            the die-to-die adapter, if it is not in rtl/ucie: <folder>/rtl/ucie and <folder>/tb/ucie/adapter are used

BUILD_ROOT, JOBS and SIM_OPT as in tb/run.py. What passed and failed is kept in results/hbf_die_tests.json.
"""
import fcntl
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
BUILD = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_die"))
OUT = Path(os.environ.get("RESULTS", ROOT / "results"))
UCIE = Path(os.environ.get("ADAPTER", ROOT))
AOU = ROOT / "third_party/tt-oca-harness-aou/RTL"
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]
MODULE = {"func": "test_die", "link": "test_die_link"}

ADAPTER = [UCIE / f"rtl/ucie/ucie_adapter{n}.sv" for n in ("_pkg", "_tx", "_rx", "_sb", "_lsm", "", "_wrap")]
MINE = [ROOT / f"rtl/hbf/{n}.sv" for n in ("hbf_sbreg_pkg", "hbf_sync", "hbf_sync_iso", "hbf_sync_rst", "hbf_sync_req", "hbf_sync_bus", "hbf_rst",
                                          "hbf_aon", "hbf_sbreg_mux", "hbf_sbreg", "hbf_sbreg_host", "hbf_base_die_fdi", "hbf_base_die_ch", "hbf_base_die")]
PKG = [ROOT / f"rtl/hbf/{n}.sv" for n in ("hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg")]


def link_core():
    """The open link core; its package first, only files that hold modules."""
    files = [AOU / "packet_def_pkg.sv"]
    for sub in ("", "AXI4MUX_3X1", "LIB", "LIB/ASYNC_APB_BRIDGE"):
        files += [f for f in sorted((AOU / sub).glob("*.*v")) if f not in files]
    return files + sorted((ROOT / "rtl/link").glob("*.sv"))


def sources(kind):
    light = [AOU / f"{n}.sv" for n in ("packet_def_pkg", "AOU_FDI_BRINGUP_CTRL", "AOU_TX_FDI_IF")] + [HERE / "link_light.sv"]
    return ([HERE / "lint.vlt"] + (light if kind == "func" else link_core()) + ADAPTER + [ROOT / "rtl/ram_1r1w.sv"] + PKG + [HERE / "channel_light.sv"] + MINE
            + [UCIE / "tb/ucie/adapter/link_rules.sv", HERE / "phy_model.sv", HERE / "npu_end.sv", HERE / "tb_die.sv"])


def tests_of(module):
    return re.findall(r"@cocotb\.test\(.*?\)\nasync def (\w+)", (HERE / f"{module}.py").read_text())


def digest(files):
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:8]


def keep(kind, params, seeds, verdicts, made_from):
    """One entry per command; a run of some tests only leaves the others of its entry as they were."""
    f = OUT / "hbf_die_tests.json"
    name = " ".join(["python tb/hbf_die/run.py", kind] + [f"{k}={v}" for k, v in params.items()])
    OUT.mkdir(exist_ok=True)
    with open(f, "a+") as h:
        fcntl.flock(h, fcntl.LOCK_EX)
        h.seek(0)
        d = json.loads(h.read() or "{}")
        old = d.get(name, {})
        tests = old.get("tests", {}) if old.get("sources") == made_from else {}
        for t, v in verdicts.items():
            tests.setdefault(t, {}).update(v)
        d[name] = {"sources": made_from, "tests": tests}
        h.truncate(0)
        h.write(json.dumps(d, indent=1, sort_keys=True) + "\n")


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    if kind == "list":
        for k, m in MODULE.items():
            print(k, *tests_of(m))
        return 0
    module = os.environ.get("MODULE", MODULE[kind])
    trace = os.environ.get("TRACE")
    build = BUILD / "_".join([kind] + [f"{k}{v}" for k, v in params.items()] + ["trace"] * bool(trace))
    build.mkdir(parents=True, exist_ok=True)
    lock = open(build / "lock", "w")            # a second run in the same folder waits
    fcntl.flock(lock, fcntl.LOCK_EX)
    r = get_runner("verilator")
    vlt = build / "public.vlt"                  # the tests touch only the ports of the bench
    vlt.write_text('`verilator_config\npublic_flat_rw -module "tb_die" -var "*"\n')
    commands, jobs = r._build_command, os.environ.get("JOBS")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                                 for i, a in enumerate(c)] for c in commands()]
    if not os.environ.get("REUSE"):
        r.build(sources=sources(kind), includes=[AOU / "AXI4MUX_3X1", AOU / "LIB/ASYNC_APB_BRIDGE"], hdl_toplevel="tb_die", build_dir=build,
                parameters={k: int(v) for k, v in params.items()}, always=True, waves=bool(trace), defines={"HBF_CDC_RANDOM": 1, "ASSERTION_ON": 1},
                build_args=WARN + ["--timescale", "1ps/1ps", "--timing", "--no-sched-zero-delay", "--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique",
                                   "--unroll-count", "48", "--output-split", "20000", *(["--trace-max-width", "128"] if trace else []),
                                   "-CFLAGS", os.environ.get("SIM_OPT", "-O2") + " -fcoroutines"])
    if os.environ.get("BUILD_ONLY"):
        return 0
    made_from = digest(sources(kind) + [HERE / f"{MODULE[kind]}.py", HERE / "host.py"])
    env = {"PYTHONPATH": f"{HERE}:{os.environ.get('PYTHONPATH', '')}", "RESULTS": str(OUT), "WORK": str(build), "DIE_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    names = os.environ["TESTCASE"].split(",") if os.environ.get("TESTCASE") else tests_of(module)
    seeds = [int(s) for s in os.environ.get("SEED", "1").split("-")]
    verdicts, bad = {}, []
    for seed in range(seeds[0], seeds[-1] + 1):
        for n in names:                         # each in its own process: an assertion ends only this one
            xml = build / f"{n}.xml"
            xml.unlink(missing_ok=True)
            try:
                r.test(hdl_toplevel="tb_die", hdl_toplevel_lang="verilog", test_module=module, build_dir=build, extra_env=env, seed=seed,
                       plusargs=["+verilator+rand+reset+2", f"+verilator+seed+{seed}"] + os.environ.get("PLUS", "").split(),
                       test_filter=rf"\.{n}(/|$)", results_xml=str(xml),
                       waves=bool(trace), test_args=["--trace-file", str(build / f"{n}.vcd")] if trace else [])
                k, f = get_results(xml)
            except (SystemExit, RuntimeError):
                k, f = 1, 1
            ok = k and not f
            bad += [] if ok else [f"{n} (seed {seed})"]
            verdicts.setdefault(n, {})[f"seed {seed}"] = "passed" if ok else "failed"
    if not os.environ.get("PLUS") and not os.environ.get("MODULE"):
        keep(kind, params, seeds, verdicts, made_from)
    print(f"{kind}: {len(names)} tests, seeds {seeds[0]}..{seeds[-1]}, failed: {', '.join(bad) or 'none'}")
    return len(bad)


if __name__ == "__main__":
    sys.exit(main())
