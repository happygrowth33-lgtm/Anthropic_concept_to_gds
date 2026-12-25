#!/usr/bin/env python3
"""Build and run the tests of the block management with Verilator + cocotb.

  python tb/hbf_blk/run.py blk  PL_LG=4       hbf_blk against model.py: every transition, random traffic, jobs, resets
  python tb/hbf_blk/run.py reset PL_LG=4      a reset in every step of the engine, and more of them in every step of the walk that follows
  python tb/hbf_blk/run.py cmd  PL_LG=4 STAGES=4    hbf_cmd, the registers of hbf_pins, the core-die model tb/hbf_boot/nand_full.sv
  python tb/hbf_blk/run.py wear PL_LG=4       a hundred thousand rewrites of random blocks -> results/hbf_blk_wear.json
  python tb/hbf_blk/run.py size PL_LG=7       full size: times of walk, bitmap, Secure Erase -> results/hbf_blk_times.json
  python tb/hbf_blk/run.py stale              results that were made from other files than those of today

  CASE=<regular expression>   only the tests with matching names; this and SEED may also stand behind the command
  SEED=<number>               or <first>-<last>, one run after the other
  KEEP=1                      use the simulator that is there if its sources are the same; BUILD_ONLY=1 build it and stop
  PLUS=<plusargs>             handed to the simulator, see mutate.py
  COVER=1                     count which lines and branches of the RTL the tests reach -> results/hbf_blk_cover.json

What passed and failed is kept in results/hbf_blk_tests.json, for the last run of every command.
"""
import fcntl
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from xml.etree import ElementTree

from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fields  # noqa: E402

for a in [a for a in sys.argv[2:] if a.startswith(("CASE=", "SEED="))]:
    sys.argv.remove(a)
    os.environ.update([a.split("=", 1)])

SETS = {"blk": ("tb_hbf_blk", "test_hbf_blk"), "cmd": ("tb_hbf_cmd", "test_hbf_cmd"), "wear": ("tb_hbf_wear", "test_hbf_wear"),
        "size": ("tb_hbf_blk", "test_hbf_size"), "reset": ("tb_hbf_blk", "test_hbf_reset")}
BLK = [f"rtl/hbf/{f}.sv" for f in ("hbf_pkg", "hbf_mgt_pkg", "hbf_fifo", "hbf_rr", "hbf_blk_ram", "hbf_blk_rdc", "hbf_blk_look", "hbf_blk_eng",
                                   "hbf_blk_core", "hbf_blk")] + ["tb/hbf_blk/ram_1r1w.sv"]
CMD = [f"rtl/hbf/{f}.sv" for f in ("hbf_pkg", "hbf_mgt_pkg", "hbf_fifo", "hbf_cmd", "hbf_pins")] + ["tb/hbf_boot/nand_full.sv"]
SIZE = {"PL_LG": 4, "BLK_LG": 3, "LB_W": 3, "SPARES": 2}
FULL = {"PL_LG": 7, "BLK_LG": 10, "LB_W": 6, "SPARES": 4}
# lay/flow/gate_test.py --pair: the finished netlist stands in hbf_blk.sv, the RTL beside it as u_rtl
PAIR = ["+define+CORE=dut.u_rtl.u_core"] if "module hbf_blk_rtl" in (ROOT / "rtl/hbf/hbf_blk.sv").read_text() else []
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]


def sources(kind):
    return [ROOT / f for f in (CMD if kind == "cmd" else BLK)] + [ROOT / f"tb/hbf_blk/{SETS[kind][0]}.sv"]


def scripts(kind):
    here = ROOT / "tb/hbf_blk"
    more = ["test_hbf_blk.py"] * (kind == "reset")             # its traffic
    return [here / f for f in ("start.py", "fields.py", "model.py", "bench.py", *more, SETS[kind][1] + ".py") if (here / f).exists()]


def digest(files):
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:8]


def command(*names):
    return " ".join([f"{k}={os.environ[k]}" for k in names if k in os.environ] + ["python", "tb/hbf_blk/run.py", *sys.argv[1:]])


def results(xml):
    """{test: passed, failed or skipped}, simulated ns"""
    tests, ns = {}, 0
    for t in ElementTree.parse(xml).iter("testcase"):
        tests[t.get("name")] = next((s for tag, s in (("failure", "failed"), ("error", "failed"), ("skipped", "skipped"))
                                     if t.find(tag) is not None), "passed")
        ns += sum(float(p.get("value")) for p in t.iter("property") if p.get("name") == "sim_time_duration")
    return tests, ns


def transitions(file):
    """What the tests of a run have counted, one line per test: how often every transition came about."""
    total = {}
    for line in file.read_text().splitlines():
        for k, n in json.loads(line).items():
            total[k] = total.get(k, 0) + n
    hit = [k for k in total if k.startswith("reset in state ")]
    resets = {f"reset in one of {len(hit)} states of the engine": sum(total.pop(k) for k in hit)} if hit else {}
    return dict(sorted(total.items())) | resets


def reached(file, points):
    """Adds up what one simulation has counted: {(source, line, column, branch): times}"""
    for line in file.read_text(errors="replace").splitlines():
        m = re.fullmatch(r"C '(.*)' (\d+)", line)
        if m:
            k = dict(x.split("\2", 1) for x in m[1].split("\1") if x)
            if Path(k["f"]).name.startswith(("hbf_blk", "hbf_cmd")):
                key = Path(k["f"]).name, int(k["l"]), int(k["n"]), k["o"]
                points[key] = points.get(key, 0) + int(m[2])


def covered(points):
    files = {f: [n for k, n in points.items() if k[0] == f] for f in sorted({k[0] for k in points})}
    text = {f: (ROOT / "rtl/hbf" / f).read_text().splitlines() for f in files}
    return {"points": len(points), "reached": sum(n > 0 for n in points.values()),
            "files": {f: f"{sum(n > 0 for n in x)} of {len(x)}" for f, x in files.items()},
            "never": [f"{f}:{line} {what}: {text[f][line - 1].strip()}" for (f, line, _, what), n in sorted(points.items()) if n == 0]}


def keep(row, file="hbf_blk_tests.json", *names):
    with open(ROOT / "results" / file, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        rows = json.loads(f.read() or "{}")
        rows[command(*names, "SEED", "CASE")] = row
        f.truncate(0)
        f.write("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n")


def stale():
    for file in ("hbf_blk_tests.json", "hbf_blk_cover.json"):
        for cmd, row in json.loads((ROOT / "results" / file).read_text()).items():
            kind = cmd.split("tb/hbf_blk/run.py ")[1].split()[0]
            if row["sources"] != digest(sources(kind) + scripts(kind)):
                print("to be repeated:", cmd)


def main():
    kind = sys.argv[1]
    if kind == "stale":
        return stale()
    top, module = SETS[kind]
    params = {k: int(v) for k, v in (a.split("=") for a in sys.argv[2:])}
    size = (FULL if params.get("PL_LG") == 7 else SIZE) | params
    if kind == "wear":
        size = SIZE | {"LB_W": 6, "SPARES": 4} | params
    if kind == "cmd":
        size = {"STAGES": 4, "MR_LAT": 2} | {k: v for k, v in size.items() if k != "SPARES"}
    cover, points = ["--coverage-line", "-Wno-UNOPTFLAT"] if os.environ.get("COVER") else [], {}
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_blk")) / "_".join(
        [top.removeprefix("tb_")] + [f"{k}{v}" for k, v in size.items()] + ["cover"] * bool(cover))
    build.mkdir(parents=True, exist_ok=True)
    lock = open(build / "lock", "w")            # a second run in the same folder waits
    fcntl.flock(lock, fcntl.LOCK_EX)
    r = get_runner("verilator")
    vlt = build / "public.vlt"                  # only the bench itself is visible to Python
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{top}" -var "*"\n')
    (build / "fields.svh").write_text(fields.svh((fields.cmd if kind == "cmd" else fields.lists)(size["PL_LG"], size["BLK_LG"], size["LB_W"])))
    commands = r._build_command
    jobs = os.environ.get("JOBS")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                                 for i, a in enumerate(c)] for c in commands()]
    hdl, stamp = digest(sources(kind) + [build / "fields.svh"]), build / "sources"
    if not (os.environ.get("KEEP") and stamp.exists() and stamp.read_text() == hdl):
        stamp.unlink(missing_ok=True)
        # registers without reset start with random contents, as on silicon
        r.build(sources=sources(kind), hdl_toplevel=top, build_dir=build, parameters=size,
                build_args=WARN + PAIR + cover + [f"-I{build}", "--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique", "-CFLAGS", "-O2"], always=True)
        stamp.write_text(hdl)
    if os.environ.get("BUILD_ONLY"):
        return
    env = {"RESULTS": str(ROOT / "results"), "WORK": str(build), "RTL": str(ROOT / "rtl/hbf"), "BLK_PARAMS": ",".join(f"{k}={v}" for k, v in size.items())}
    seeds = [int(s) for s in os.environ.get("SEED", "1").split("-")]
    case, passed, failed, total = os.environ.get("CASE"), 0, [], 0
    counts = build / "count.txt"
    counts.write_text("")
    for seed in range(seeds[0], seeds[-1] + 1):
        xml, dat = build / f"{kind}.xml", build / "coverage.dat"
        xml.unlink(missing_ok=True)
        dat.unlink(missing_ok=True)
        try:
            r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, extra_env=env, seed=seed, test_filter=case,
                   results_xml=str(xml), plusargs=["+verilator+rand+reset+2", f"+verilator+seed+{seed}", f"+seq={build}/seq.hex", f"+out={build}/pec.txt"]
                   + os.environ.get("PLUS", "").split())
            tests, ns = results(xml)
        except RuntimeError:                    # an assertion has stopped the simulator, so there is no list of tests
            tests, ns = {"stopped by an assertion": "failed"}, 0
        if dat.exists():
            reached(dat, points)
        passed, total = passed + sum(s == "passed" for s in tests.values()), total + ns
        failed += [f"{t}, seed {seed}" for t, s in tests.items() if s == "failed"]
    if not os.environ.get("PLUS") and (not case or len(seeds) > 1):
        row = {"passed": passed, "failed": failed, "date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
               "sources": digest(sources(kind) + scripts(kind)), "simulated_cycles": round(total)}
        if cover:
            keep(row | covered(points), "hbf_blk_cover.json", "COVER")
        else:
            keep(row | ({"transitions": transitions(counts)} if counts.stat().st_size else {}))
    sys.exit(passed == 0 or bool(failed))


if __name__ == "__main__":
    main()
