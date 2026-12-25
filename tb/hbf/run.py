#!/usr/bin/env python3
"""Build and run one test of the HBF base die with Verilator + cocotb.

  python tb/hbf/run.py read    PL_LG=5        functional tests of the read path (rtl/hbf/hbf_rd_core.sv)
  python tb/hbf/run.py latency PL_LG=7        unloaded reads and hits -> results/hbf_read_latency.json
  python tb/hbf/run.py nand    PL_LG=4        the core-die model by itself
  python tb/hbf/run.py misuse  PL_LG=4        every misuse of the core dies must stop the simulation
  python tb/hbf/run.py client  BANK_LG=4      tb/test_channel.py: four hbf_rd_lane on the real read path
  python tb/hbf/run.py chan    BANK_LG=5      tb/test_bandwidth.py on the real read path: sustained bandwidth
                                              -> results/hbf_read_bandwidth.json; TR, SENSE, LAYOUTS, WINDOW
                                              as for tb/run.py bandwidth
  python tb/hbf/run.py single  BANK_LG=5      the same with 64 single reads per page, TR=<ns,ns,...>
  python tb/hbf/run.py stale                  results that were made from other files than those of today

  MODEL=1                     for chan and single: the behavioural channel tb/hbf_ch_model.sv in place of the design,
                              same traffic, same window; its rate goes into the rows of the design as model_gbs
  DEC=sw                      the software decoder tb/hbf/bch_dec_sw.sv instead of rtl/hbf_ecc
  CASE=<regular expression>   only the tests with matching names
  SEED=<number>               or <first>-<last>, one run after the other
  KEEP=1                      use the simulator that is there if its sources are the same; BUILD_ONLY=1 build it and stop
  PLUS=<plusargs>             handed to the simulator, see mutate.py

What passed and failed is kept in results/hbf_read_tests.json, for the last run of every command.
"""
import fcntl
import hashlib
import json
import os
import random
import sys
from pathlib import Path
from xml.etree import ElementTree

from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parent.parent.parent
SETS = {"read": ("tb_hbf_rd", "test_hbf_read"),
        "latency": ("tb_hbf_rd", "test_hbf_latency"),
        "nand": ("tb_nand", "test_nand"),
        "misuse": ("tb_nand", "test_nand"),
        "client": ("tb_channel", "test_channel"),
        "chan": ("tb_channel", "test_bandwidth"),
        "single": ("tb_channel", "test_hbf_single")}
READ = ["hbf_pkg", "hbf_rr", "hbf_fifo", "hbf_ram_bw", "hbf_ecc_dec", "hbf_scr", "hbf_rd_port", "hbf_rd_xbar", "hbf_rd_plane",
        "hbf_rd_dir", "hbf_rd_sense", "hbf_rd_fill", "hbf_rd_core"]        # what the read path consists of
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]
ONCE = ["bch_dec", "hbf_rd_port", "hbf_rd_dir", "hbf_rd_plane", "hbf_rd_fill"]
MISUSE = 10                                     # cases in test_nand.py
KEYS = ("banks", "slots", "tr_ns", "tr_wl", "tr_blk", "layout", "burst", "window")     # what makes a row of the bandwidth table


def sources(top):
    ecc = [ROOT / f"rtl/hbf_ecc/{f}.sv" for f in ("bch_code_pkg", "bch_root", "bch_dec")]
    if os.environ.get("DEC") == "sw":
        ecc = [ROOT / "tb/hbf/bch_dec_sw.sv"]
    rtl = ecc + [ROOT / f"rtl/hbf/{f}.sv" for f in READ] + [ROOT / "rtl/ram_1r1w.sv"]
    nand = [ROOT / "tb/hbf/nand_model.sv"]
    if top == "tb_nand":
        return nand + [ROOT / "tb/hbf/tb_nand.sv"]
    if top == "tb_channel":
        channel = [ROOT / "rtl/ram_1r1w.sv", ROOT / "tb/hbf_ch_model.sv"] if os.environ.get("MODEL") else \
            rtl + nand + [ROOT / "tb/hbf/hbf_ch_real.sv"]
        return channel + [ROOT / f"rtl/{f}.sv" for f in ("hbf_rd_lane", "hbf_rd_lane_ctl", "hbf_rd_lane_dp", "npu_ramfifo")] + [ROOT / "tb/tb_channel.sv"]
    return rtl + nand + [ROOT / f"tb/hbf/{top}.sv"]


def digest(files):
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:8]


def scripts(module):
    return [f for f in (ROOT / f"tb/hbf/{module}.py", ROOT / f"tb/{module}.py", ROOT / "tb/hbf/ref.py") if f.exists()]


def stale():
    for cmd, row in json.loads((ROOT / "results/hbf_read_tests.json").read_text()).items():
        words = cmd.split()
        os.environ["DEC"] = "sw" if "DEC=sw" in words else ""
        top, module = SETS[words[words.index("tb/hbf/run.py") + 1]]
        if row.get("sources") != digest(sources(top) + scripts(module)):
            print("to be repeated:", cmd)


def merge(new, out):
    """Rows of this run replace the rows with the same conditions. A run with MODEL=1 only adds its rate to them."""
    key = lambda r: tuple(str(r[k]) for k in KEYS)
    rows = {key(r): r for r in (json.loads(out.read_text()) if out.exists() else [])}
    for r in json.loads(new.read_text()) if new.exists() else []:
        r["window"] = os.environ.get("WINDOW", "default")
        old = rows.get(key(r), {})
        if os.environ.get("MODEL"):
            old["model_gbs"] = r["gbs"]
        else:
            rows[key(r)] = r | {"model_gbs": old.get("model_gbs"), "command": command("DEC", "TR", "SENSE", "LAYOUTS", "WINDOW")}
    out.write_text("[\n" + ",\n".join(" " + json.dumps(rows[k]) for k in sorted(rows)) + "\n]\n")


def command(*names):
    return " ".join([f"{k}={os.environ[k]}" for k in names if k in os.environ] + ["python", "tb/hbf/run.py", *sys.argv[1:]])


def results(xml):
    """{test: passed, failed or skipped}, simulated ns"""
    tests, ns = {}, 0
    for t in ElementTree.parse(xml).iter("testcase"):
        tests[t.get("name")] = next((s for tag, s in (("failure", "failed"), ("error", "failed"), ("skipped", "skipped"))
                                     if t.find(tag) is not None), "passed")
        ns += sum(float(p.get("value")) for p in t.iter("property") if p.get("name") == "sim_time_duration")
    return tests, ns


def keep(passed, failed, made_from, ns=None):
    """One line per command in the list of tests."""
    ecc = ROOT / "rtl/hbf_ecc/bch_dec.sv"
    row = {"passed": passed, "failed": failed, "sources": made_from}
    if sys.argv[1] not in ("nand", "misuse"):
        row["decoder"] = "tb/hbf/bch_dec_sw.sv" if os.environ.get("DEC") == "sw" else \
            f"rtl/hbf_ecc/bch_dec.sv, sha256 {hashlib.sha256(ecc.read_bytes()).hexdigest()[:8]}"
    if ns:
        row["simulated_ns"] = round(ns)
    with open(ROOT / "results/hbf_read_tests.json", "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        rows = json.loads(f.read() or "{}")
        rows[command("DEC", "SEED", "CASE")] = row
        f.truncate(0)
        f.write("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n")


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    if kind == "stale":
        return stale()
    top, module = SETS[kind]
    model = bool(os.environ.get("MODEL"))
    assert not model or kind in ("chan", "single"), "MODEL=1 is for the bandwidth only"
    tag = "_".join([top.removeprefix("tb_")] + [f"{k}{v}" for k, v in params.items()] + ["model" if model else os.environ.get("DEC", "")]).rstrip("_")
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf")) / tag
    build.mkdir(parents=True, exist_ok=True)
    lock = open(build / "lock", "w")            # a second run in the same folder waits, they share the log files
    fcntl.flock(lock, fcntl.LOCK_EX)
    r = get_runner("verilator")
    vlt = build / "public.vlt"                  # only the bench itself is visible to Python, see tb/run.py
    # and what is there more than once is compiled only once
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{top}" -var "*"\n' +
                   "".join(f'no_inline -module "{m}"\n' for m in ONCE if top != "tb_nand" and not model))
    commands = r._build_command
    jobs = os.environ.get("JOBS")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                                 for i, a in enumerate(c)] for c in commands()]
    hdl, stamp = digest(sources(top)), build / "sources"
    made_from = digest(sources(top) + scripts(module))
    if not (os.environ.get("KEEP") and stamp.exists() and stamp.read_text() == hdl):
        stamp.unlink(missing_ok=True)
        # registers without reset start with random contents, as on silicon
        r.build(sources=sources(top), hdl_toplevel=top, build_dir=build, parameters={k: int(v) for k, v in params.items()},
                build_args=WARN + ["--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique",
                                   "-CFLAGS", os.environ.get("SIM_OPT", "-O2")], always=True)
        stamp.write_text(hdl)
    if os.environ.get("BUILD_ONLY"):
        return
    sys.path.insert(1, str(ROOT / "tb"))        # the simulator looks for the tests where this script would
    env = {"RESULTS": str(ROOT / "results"), "WORK": str(build),
           "HBF_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    seeds = [int(s) for s in os.environ.get("SEED", "1").split("-")]
    plus = [f"+dir={build}", f"+nandlog={build}/nand.log", "+verilator+rand+reset+2"] + os.environ.get("PLUS", "").split()
    if top == "tb_nand":                        # contents for the test of +mem=
        mem = build / "mem.hex"
        rng = random.Random(1)
        mem.write_text("".join(f"{rng.getrandbits(512):0128x}\n" for _ in range(1 << 14)))
        env |= {"MEM_FILE": str(mem)}
        plus += [f"+mem={mem}"]
    case = os.environ.get("CASE")
    bandwidth = kind in ("chan", "single")
    if bandwidth:
        env |= {"RESULTS": str(build), "TAG": "rows"}   # merged below
        plus[1:2] = []
        (build / "rows.json").unlink(missing_ok=True)
    if kind != "misuse":
        passed, failed, total = 0, [], 0
        for seed in range(seeds[0], seeds[-1] + 1):
            xml = build / f"{kind}.xml"
            xml.unlink(missing_ok=True)
            r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, extra_env=env, seed=seed, test_filter=case,
                   results_xml=str(xml), plusargs=plus + [f"+verilator+seed+{seed}"])
            tests, ns = results(xml)
            passed, total = passed + sum(s == "passed" for s in tests.values()), total + ns
            failed += [f"{t}, seed {seed}" for t, s in tests.items() if s == "failed"]
        if bandwidth:
            merge(build / "rows.json", ROOT / "results/hbf_read_bandwidth.json")
        elif not os.environ.get("PLUS") and (not case or len(seeds) > 1):
            keep(passed, failed, made_from, total)
        sys.exit(passed == 0 or bool(failed))
    caught = 0
    for n in range(MISUSE):                     # the simulation must die, with a message of the model
        log = build / f"misuse{n}.log"
        try:
            r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, seed=seeds[0],
                   extra_env={**env, "MISUSE": str(n)}, results_xml=str(build / "misuse.xml"), log_file=str(log), test_filter="misuse")
        except (SystemExit, RuntimeError):
            pass
        lines = [s for s in log.read_text().splitlines() if "nand_model:" in s]
        caught += bool(lines)
        print(f"misuse {n}: {lines[0].split('nand_model:')[1].strip() if lines else 'NOT NOTICED'}")
    print(f"{caught} of {MISUSE} misuses noticed")
    keep(caught, MISUSE - caught, made_from)
    sys.exit(caught != MISUSE)


if __name__ == "__main__":
    main()
