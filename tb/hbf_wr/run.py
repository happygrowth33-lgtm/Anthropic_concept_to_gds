#!/usr/bin/env python3
"""Build and run the tests of the write path of an HBF channel (rtl/hbf/hbf_wr_core.sv) with Verilator + cocotb.

  python tb/hbf_wr/run.py write  [PL_LG=4 BLK_LG=3 LB_W=3 UN_LG=6 STAGES=4 ...]   functional tests
  python tb/hbf_wr/run.py rate   [PL_LG=7 UN_LG=6 ...]      write rate at full size -> results/hbf_wr_rate.json
  python tb/hbf_wr/run.py places [UN_LG=3 CM_LG=8 OID_W=4]  more commands than places, small tables
  python tb/hbf_wr/run.py stale                            results that were made from other files than those of today

  CASE=<regular expression>   only the tests with matching names
  SEED=<number>               or <first>-<last>, one run after the other
  KEEP=1                      use the simulator that is there if its sources are the same; BUILD_ONLY=1 build it and stop
  PLUS=<plusargs>             handed to the simulator, see mutate.py
  RTL=<folder>                hbf_wr_*.sv from there instead of rtl/hbf
  DAT=1                       the parts of the layout, hbf_wr_ctl and hbf_dat, in place of hbf_wr_core and hbf_cmd
  GL=<folder>[,<folder>]      finished netlists beside their RTL, made by lay/write/gl_pair.py; needs the full size PL_LG=7 BLK_LG=10 LB_W=6

What passed and failed is kept in results/hbf_wr_tests.json, for the last run of every command.
"""
import fcntl
import hashlib
import json
import os
import sys
from pathlib import Path
from xml.etree import ElementTree

from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parent.parent.parent
HERE = ROOT / "tb/hbf_wr"
TESTS = {"write": "test_hbf_wr", "rate": "test_wr_rate", "places": "test_wr_places"}
SMALL = {"PL_LG": 4, "BLK_LG": 3, "LB_W": 3}                    # sizes for the function
FULL = {"PL_LG": 7, "BLK_LG": 3, "LB_W": 2}
MINE = ["hbf_wr_pkg", "hbf_wr_in", "hbf_wr_ans", "hbf_wr_dir", "hbf_wr_pln", "hbf_wr_ld", "hbf_wr_fw", "hbf_wr_ctl", "hbf_wr_way", "hbf_wr_dat", "hbf_wr_core",
        "hbf_scr"]
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]
TOP = "tb_hbf_wr"


for _a in [x for x in sys.argv if x.split("=")[0] in ("CASE", "SEED", "DAT")]:      # behind the command, too: lay/flow/gate_test.py has no other way
    sys.argv.remove(_a); os.environ.update([_a.split("=", 1)])
GL = [Path(x) for x in os.environ.get("GL", "").split(",") if x]


def rtl(name):
    other = os.environ.get("RTL")
    for d in GL:
        if (d / f"{name}.sv").exists():
            return d / f"{name}.sv"
    return Path(other) / f"{name}.sv" if other and name in MINE else ROOT / f"rtl/hbf/{name}.sv"


def sources():
    dat = [rtl("hbf_boot_pkg"), *(rtl(m) for m in ("hbf_way", "hbf_boot_dat", "hbf_dat")), HERE / "dut_dat.sv"] if os.environ.get("DAT") else []
    gl = [f for d in GL for f in sorted(d.glob("*_gl.*v"))]
    return ([rtl("hbf_pkg"), rtl("hbf_mgt_pkg"), rtl("hbf_wr_pkg"), ROOT / "rtl/hbf_ecc/bch_code_pkg.sv", ROOT / "rtl/hbf_ecc/bch_enc.sv",
             HERE / "ram_1r1w.sv"] + [rtl(m) for m in ("hbf_ram_bw", "hbf_rr", "hbf_fifo", *(m for m in MINE if m != "hbf_wr_pkg"), "hbf_cmd", "hbf_pins")]
            + [ROOT / "tb/hbf_boot/nand_full.sv", HERE / "blk_model.sv", HERE / "rd_model.sv", *gl, *dat, HERE / f"{TOP}.sv"])


def where():
    """The bench looks into hbf_wr_ctl, hbf_wr_dir and hbf_dat: with a netlist beside it (GL, or lay/flow/gate_test.py --pair) the RTL is called u_rtl"""
    names = {b for b in ("hbf_wr_ctl", "hbf_wr_dir", "hbf_dat") if rtl(b).exists() and f"module {b}_rtl" in rtl(b).read_text()}
    ctl = "u_dut.u_ctl" + ".u_rtl" * ("hbf_wr_ctl" in names)
    return [f"+define+{m}={p}.u_rtl" for b, m, p in (("hbf_wr_ctl", "CTL", "u_dut.u_ctl"), ("hbf_wr_dir", "DIR", f"{ctl}.u_dir"), ("hbf_dat", "DAT", "u_dut.u_dat")) if b in names]


def scripts(kind):
    return [HERE / f"{TESTS[kind]}.py", HERE / "ref_wr.py", HERE / "bench_wr.py"]


def digest(files):
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:8]


def command(*names):
    return " ".join([f"{k}={os.environ[k]}" for k in names if k in os.environ] + ["python", "tb/hbf_wr/run.py", *sys.argv[1:]])


def keep(file, key, row):
    """One row per command in a file of results. Several runs may write at the same time."""
    with open(ROOT / "results" / file, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        rows = json.loads(f.read() or "{}")
        rows[key] = row
        f.truncate(0)
        f.write("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n")


def results(xml):
    """{test: passed, failed or skipped}, simulated ns"""
    tests, ns = {}, 0
    for t in ElementTree.parse(xml).iter("testcase"):
        tests[t.get("name")] = next((s for tag, s in (("failure", "failed"), ("error", "failed"), ("skipped", "skipped"))
                                     if t.find(tag) is not None), "passed")
        ns += sum(float(p.get("value")) for p in t.iter("property") if p.get("name") == "sim_time_duration")
    return tests, ns


def stale():
    for file in ("hbf_wr_tests.json", "hbf_wr_rate.json"):
        path = ROOT / "results" / file
        for cmd, row in json.loads(path.read_text()).items() if path.exists() else ():
            words = cmd.split()
            if row.get("sources") != digest(sources() + scripts(words[words.index("tb/hbf_wr/run.py") + 1])):
                print("to be repeated:", cmd)


def main():
    kind = sys.argv[1]
    if kind == "stale":
        return stale()
    params = {**(FULL if kind == "rate" else SMALL), **{k: int(v) for k, v in (a.split("=") for a in sys.argv[2:])}}
    tag = "_".join(["wr"] + [f"{k}{v}" for k, v in params.items()] + (["other"] if os.environ.get("RTL") else []) + (["dat"] if os.environ.get("DAT") else []) + [f"gl_{d.name}" for d in GL])
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_wr")) / tag
    build.mkdir(parents=True, exist_ok=True)
    lock = open(build / "lock", "w")                            # a second run in the same folder waits
    fcntl.flock(lock, fcntl.LOCK_EX)
    r = get_runner("verilator")
    vlt = build / "public.vlt"                                  # only the bench itself is visible to Python, and one clock
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{TOP}" -var "*"\npublic_flat_rw -module "hbf_wr_dir" -var "now"\n')
    commands, jobs = r._build_command, os.environ.get("JOBS")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                                 for i, a in enumerate(c)] for c in commands()]
    hdl, stamp = digest(sources()), build / "sources"
    if not (os.environ.get("KEEP") and stamp.exists() and stamp.read_text() == hdl):
        stamp.unlink(missing_ok=True)
        # registers without reset start with random contents, as on silicon
        r.build(sources=sources(), hdl_toplevel=TOP, build_dir=build, parameters=params,
                build_args=WARN + (["+define+WITH_DAT", "-Wno-UNDRIVEN"] if os.environ.get("DAT") else []) + where() + ["--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique",
                                   "-CFLAGS", os.environ.get("SIM_OPT", "-O2")], always=True)
        stamp.write_text(hdl)
    if os.environ.get("BUILD_ONLY"):
        return
    made_from = digest(sources() + scripts(kind))
    seeds = [int(s) for s in os.environ.get("SEED", "1").split("-")]
    plus = [f"+dir={build}", "+verilator+rand+reset+2"] + os.environ.get("PLUS", "").split()
    env = {"RESULTS": str(ROOT / "results"), "WORK": str(build), "WR_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    case = os.environ.get("CASE")
    passed, failed, total = 0, [], 0
    for seed in range(seeds[0], seeds[-1] + 1):
        xml = build / f"{kind}.xml"
        xml.unlink(missing_ok=True)
        r.test(hdl_toplevel=TOP, hdl_toplevel_lang="verilog", test_module=TESTS[kind], build_dir=build, extra_env=env, seed=seed, test_filter=case,
               results_xml=str(xml), plusargs=plus + [f"+verilator+seed+{seed}"])
        tests, ns = results(xml)
        passed, total = passed + sum(s == "passed" for s in tests.values()), total + ns
        failed += [f"{t}, seed {seed}" for t, s in tests.items() if s == "failed"]
    if not os.environ.get("PLUS") and not os.environ.get("RTL") and not GL and (not case or len(seeds) > 1):
        row = {"passed": passed, "failed": failed, "sources": made_from, "simulated_ns": round(total)}
        rows = build / "rate.json"
        if kind == "rate" and rows.exists():
            row["rows"] = json.loads(rows.read_text())
        keep("hbf_wr_rate.json" if kind == "rate" else "hbf_wr_tests.json", command("SEED", "CASE", "LONG", "ROUNDS", "DAT"), row)
    sys.exit(passed == 0 or bool(failed))


if __name__ == "__main__":
    main()
