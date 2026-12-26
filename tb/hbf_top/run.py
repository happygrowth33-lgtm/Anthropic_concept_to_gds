#!/usr/bin/env python3
"""Build and run the tests of one complete HBF channel (rtl/hbf/hbf_channel.sv) with Verilator + cocotb.

  python tb/hbf_top/run.py top  PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4     every function, small sizes
  python tb/hbf_top/run.py rate PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4    rate and latency with all planes
                                                                     -> results/hbf_top_rate.json
  python tb/hbf_top/run.py widths PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4  the same reads at four rates of the link -> results/hbf_top_widths.json
  CASE='silent$' python tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=0 BOOT_LIMIT=60000
  python tb/hbf_top/run.py start PL_LG=4 BLK_LG=4 LB_W=2 STAGES=0 BOOT_LIMIT=60000
                                                                     core dies that do not answer. hbf_boot gives them 16 ms for every answer,
                                                                     too long to simulate: here a copy of it with so many cycles is built

Every test gets a simulation of its own: the model of the core dies keeps what the test before has written and broken.

  CASE=<regular expression>   only the tests with matching names
  FIRST=1                     stop behind the first one that fails
  SEED=<number>               or <first>-<last>, one run after the other
  KEEP=1                      use the simulator that is there if its sources are the same; BUILD_ONLY=1 build it and stop
  RTL=<folder>                take the design from there and not from rtl/
  PLUS=<plusargs>             handed to the simulator

What passed and failed is kept in results/hbf_top_tests.json, for the last run of every command, with the digest of the circuits
of the channel ("rtl") and that of circuits, bench and tests together ("sources").
"""
import fcntl
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from xml.etree import ElementTree

from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
RES = ROOT / "results/hbf_top_tests.json"
TOP = "tb_hbf_top"
SETS = {"top": "test_hbf_top", "start": "test_hbf_top_start", "rate": "test_hbf_rate", "widths": "test_hbf_widths"}
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]
ONCE = ["bch_dec", "bch_enc", "hbf_rd_port", "hbf_rd_dir", "hbf_rd_plane", "hbf_rd_fill", "hbf_scr"]    # translated once each
PKG = ["hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg", "hbf_boot_pkg"]
PART = ["hbf_fifo", "hbf_rr", "hbf_way", "hbf_tap", "hbf_adm_rt", "hbf_mgt", "hbf_dat", "hbf_ram_bw", "hbf_scr", "hbf_ecc_dec", "hbf_rd_*",
        "hbf_wr_*", "hbf_blk*", "hbf_cmd", "hbf_csr*", "hbf_route*", "hbf_log", "hbf_boot*", "hbf_therm", "hbf_pins", "hbf_channel"]


def sources():
    rtl  = Path(os.environ.get("RTL", ROOT / "rtl"))
    pkg  = [rtl / f"hbf/{p}.sv" for p in PKG]
    for f in sorted((rtl / "hbf").glob("hbf_wr_pkg.sv")):
        pkg.append(f)
    rest = []
    for part in PART:
        rest += [f for f in sorted((rtl / "hbf").glob(part + ".sv")) if f not in pkg + rest]
    ecc = [rtl / f"hbf_ecc/{f}.sv" for f in ("bch_code_pkg", "bch_root", "bch_dec", "bch_dec_seq", "bch_enc")]
    return ecc + [HERE / "ram_1r1w.sv"] + pkg + rest \
        + [ROOT / "tb/hbf_boot/nand_full.sv", HERE / f"{TOP}.sv"]


def shortened(files, build, limit):
    """hbf_boot with another number for LIMIT, everything else as it is."""
    old = next(f for f in files if f.name == "hbf_boot.sv")
    text, n = re.subn(r"(parameter int LIMIT\s*=\s*)[\d_]+", rf"\g<1>{int(limit)}", old.read_text())
    assert n == 1, f"{old}: LIMIT is not where it was"
    new = build / old.name
    if not new.exists() or new.read_text() != text:
        new.write_text(text)
    return [new if f == old else f for f in files]


def digest(files):
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:8]


def circuits():
    """Digest of the circuits of the channel, without bench and tests."""
    return digest([f for f in sources() if ROOT / "tb" not in f.parents])


def scripts(module):
    return [HERE / f for f in (f"{module}.py", "host.py", "ref_top.py")]


def chosen(module):
    """Names of the tests that CASE asks for."""
    names = re.findall(r"^async def (\w+)\(dut\)", (HERE / f"{module}.py").read_text(), re.M)
    return [n for n in names if re.search(os.environ.get("CASE", ""), f"{module}.{n}")]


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


def keep(passed, failed, made_from, rtl, ns):
    """One line per command in the list of tests."""
    with open(RES, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        rows = json.loads(f.read() or "{}")
        rows[command("SEED", "CASE")] = {"passed": passed, "failed": failed, "sources": made_from, "rtl": rtl, "simulated_ns": round(ns)}
        f.truncate(0)
        f.write("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n")


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    module = SETS[kind]
    tag = "_".join(["top"] + [f"{k}{v}" for k, v in params.items()])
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
    src, limit = sources(), params.pop("BOOT_LIMIT", None)
    made_from, rtl, stamp = digest(src + scripts(module)), circuits(), build / "sources"
    if limit:
        src = shortened(src, build, limit)
    hdl = digest(src)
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
    env = {"RESULTS": str(ROOT / "results"), "WORK": str(build),
           "TOP_PARAMS": ",".join(f"{k}={v}" for k, v in {**params, "BOOT_LIMIT": limit or 16_000_000}.items()),
           "COMMAND": command("SEED", "CASE"), "SOURCES": made_from, "CIRCUITS": rtl}
    seeds = [int(s) for s in os.environ.get("SEED", "1").split("-")]
    passed, failed, total, todo = 0, [], 0, chosen(module)
    if not todo:
        sys.exit(f"no test of {module}.py matches {os.environ['CASE']}")
    for seed, name in ((s, n) for s in range(seeds[0], seeds[-1] + 1) for n in todo):
        if failed and os.environ.get("FIRST"):
            break
        xml = build / f"{kind}.xml"
        xml.unlink(missing_ok=True)
        r.test(hdl_toplevel=TOP, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, extra_env=env, seed=seed,
               test_filter=rf"\.{name}$", results_xml=str(xml),
               plusargs=["+verilator+rand+reset+2", f"+verilator+seed+{seed}", f"+dir={build}", f"+nandlog={build}/nand.log",
                         *os.environ.get("PLUS", "").split()])
        tests, ns = results(xml) if xml.exists() else ({f"{name}, simulator stopped": "failed"}, 0)
        passed += sum(s == "passed" for s in tests.values())
        failed += [f"{n} (seed {seed}{', not run: needs BOOT_LIMIT=60000' if s == 'skipped' else ''})" for n, s in tests.items() if s != "passed"]
        total  += ns
    keep(passed, failed, made_from, rtl, total)
    print(f"{passed} passed, {len(failed)} failed: {', '.join(failed) or '-'}")
    sys.exit(bool(failed) or not passed)


if __name__ == "__main__":
    main()
