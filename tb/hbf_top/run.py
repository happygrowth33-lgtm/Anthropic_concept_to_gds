#!/usr/bin/env python3
"""Build and run the tests of one complete HBF channel (rtl/hbf/hbf_channel.sv) with Verilator + cocotb.

  python tb/hbf_top/run.py top  PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4     every function, small sizes
  python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=4 LB_W=2 STAGES=4     rate and latency with all planes
                                                                     -> results/hbf_top_rate.json

  CASE=<regular expression>   only the tests with matching names
  SEED=<number>               or <first>-<last>, one run after the other
  KEEP=1                      use the simulator that is there if its sources are the same; BUILD_ONLY=1 build it and stop
  RTL=<folder>                take the design from there and not from rtl/
  WR=easy                     the simple write path wr_easy.sv of this folder in place of hbf_wr_core
  PLUS=<plusargs>             handed to the simulator

What passed and failed is kept in results/hbf_top_tests.json, for the last run of every command.
"""
import fcntl
import hashlib
import json
import os
import sys
from pathlib import Path
from xml.etree import ElementTree

from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
RES = ROOT / "results/hbf_top_tests.json"
TOP = "tb_hbf_top"
SETS = {"top": "test_hbf_top", "rate": "test_hbf_rate"}
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]
ONCE = ["bch_dec", "bch_enc", "hbf_rd_port", "hbf_rd_dir", "hbf_rd_plane", "hbf_rd_fill", "hbf_scr"]    # translated once each
PKG = ["hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg", "hbf_boot_pkg"]
PART = ["hbf_fifo", "hbf_rr", "hbf_ram_bw", "hbf_scr", "hbf_ecc_dec", "hbf_rd_*", "hbf_wr_*", "hbf_blk*", "hbf_cmd", "hbf_csr*", "hbf_route*",
        "hbf_log", "hbf_boot*", "hbf_therm", "hbf_pins", "hbf_channel"]


def sources():
    rtl  = Path(os.environ.get("RTL", ROOT / "rtl"))
    easy = os.environ.get("WR") == "easy"
    pkg  = [rtl / f"hbf/{p}.sv" for p in PKG]
    for f in sorted((rtl / "hbf").glob("hbf_wr_pkg.sv")):
        pkg.append(f)
    rest = []
    for part in PART:
        rest += [f for f in sorted((rtl / "hbf").glob(part + ".sv")) if f not in pkg + rest and not (easy and f.name.startswith("hbf_wr_"))]
    return [rtl / f"hbf_ecc/{f}.sv" for f in ("bch_code_pkg", "bch_dec", "bch_enc")] + [HERE / "ram_1r1w.sv"] + pkg + rest \
        + [HERE / "wr_easy.sv"] * easy + [ROOT / "tb/hbf_boot/nand_full.sv", HERE / f"{TOP}.sv"]


def digest(files):
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:8]


def scripts(module):
    return [HERE / f for f in (f"{module}.py", "host.py", "ref_top.py")]


def command(*names):
    return " ".join([f"{k}={os.environ[k]}" for k in names if k in os.environ] + ["python", "tb/hbf_top/run.py", *sys.argv[1:]])


def results(xml):
    """{test: passed, failed or skipped}, simulated ns"""
    tests, ns = {}, 0
    for t in ElementTree.parse(xml).iter("testcase"):
        tests[t.get("name")] = next((s for tag, s in (("failure", "failed"), ("error", "failed"), ("skipped", "skipped"))
                                     if t.find(tag) is not None), "passed")
        ns += sum(float(p.get("value")) for p in t.iter("property") if p.get("name") == "sim_time_duration")
    return tests, ns


def keep(passed, failed, made_from, ns):
    """One line per command in the list of tests."""
    with open(RES, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        rows = json.loads(f.read() or "{}")
        rows[command("SEED", "CASE", "WR")] = {"passed": passed, "failed": failed, "sources": made_from, "simulated_ns": round(ns)}
        f.truncate(0)
        f.write("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n")


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    module = SETS[kind]
    tag = "_".join(["top"] + [f"{k}{v}" for k, v in params.items()] + ([os.environ["WR"]] if os.environ.get("WR") else []))
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_top")) / tag
    build.mkdir(parents=True, exist_ok=True)
    lock = open(build / "lock", "w")            # a second run in the same folder waits, they share the log files
    fcntl.flock(lock, fcntl.LOCK_EX)
    r = get_runner("verilator")
    vlt = build / "public.vlt"                  # only the bench itself is visible to Python
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{TOP}" -var "*"\n' + "".join(f'no_inline -module "{m}"\n' for m in ONCE))
    commands = r._build_command
    jobs = os.environ.get("JOBS")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                                 for i, a in enumerate(c)] for c in commands()]
    src = sources()
    hdl, stamp = digest(src), build / "sources"
    if not (os.environ.get("KEEP") and stamp.exists() and stamp.read_text() == hdl):
        stamp.unlink(missing_ok=True)
        # registers without reset start with random contents, as on silicon
        r.build(sources=src, hdl_toplevel=TOP, build_dir=build, parameters={k: int(v) for k, v in params.items()},
                build_args=WARN + ["--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique",
                                   "-CFLAGS", os.environ.get("SIM_OPT", "-O2")], always=True)
        stamp.write_text(hdl)
    if os.environ.get("BUILD_ONLY"):
        return
    sys.path[1:1] = [str(HERE)]                 # the simulator looks for the tests where this script would
    env = {"RESULTS": str(ROOT / "results"), "WORK": str(build), "TOP_PARAMS": ",".join(f"{k}={v}" for k, v in params.items()),
           "COMMAND": command("SEED", "CASE", "WR")}
    seeds = [int(s) for s in os.environ.get("SEED", "1").split("-")]
    passed, failed, total = 0, [], 0
    for seed in range(seeds[0], seeds[-1] + 1):
        xml = build / f"{kind}.xml"
        xml.unlink(missing_ok=True)
        r.test(hdl_toplevel=TOP, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, extra_env=env, seed=seed,
               test_filter=os.environ.get("CASE"), results_xml=str(xml),
               plusargs=["+verilator+rand+reset+2", f"+verilator+seed+{seed}", f"+dir={build}", f"+nandlog={build}/nand.log",
                         *os.environ.get("PLUS", "").split()])
        tests, ns = results(xml) if xml.exists() else ({"simulator stopped": "failed"}, 0)
        passed += sum(s == "passed" for s in tests.values())
        failed += [f"{n} (seed {seed})" for n, s in tests.items() if s == "failed"]
        total  += ns
    keep(passed, failed, digest(src + scripts(module)), total)
    print(f"{passed} passed, {len(failed)} failed: {', '.join(failed) or '-'}")
    sys.exit(bool(failed) or not passed)


if __name__ == "__main__":
    main()
