#!/usr/bin/env python3
"""Build and run one test of the start-up part of the HBF base die with Verilator + cocotb.

  python tb/hbf_boot/run.py nand    PL_LG=6             tb/hbf/test_nand.py, unchanged, on the full core-die model
  python tb/hbf_boot/run.py misuse  PL_LG=6             every misuse of the core dies must stop the simulation
  python tb/hbf_boot/run.py full    PL_LG=4 BLK_LG=3    what the full model has more: reset, loss of power, factory marks
  python tb/hbf_boot/run.py pair    PL_LG=6             old and new model side by side, every pin in every cycle
  python tb/hbf_boot/run.py speed   PL_LG=7 ONLY=2      simulated cycles per second, ONLY=1 the old model
  python tb/hbf_boot/run.py boot    PL_LG=4 BLK_LG=3 .. hbf_boot with the core dies
  python tb/hbf_boot/run.py time    PL_LG=7 BLK_LG=10 LB_W=6 SPARES=4 LIMIT=16000000 REST_LG=10    from reset to run, full size
  python tb/hbf_boot/run.py therm                       hbf_therm with a thermal model of the stack; NCH=8 a stack of 8 dies

  CASE=<regular expression>   only the tests with matching names
  SEED=<number>               or <first>-<last>, one run after the other
  KEEP=1                      use the simulator that is there if its sources are the same; BUILD_ONLY=1 build it and stop
  PLUS=<plusargs>             handed to the simulator, see mutate.py

What passed and failed is kept in results/hbf_boot_tests.json, for the last run of every command.
"""
import fcntl
import hashlib
import json
import os
import random
import re
import shlex
import sys
from pathlib import Path
from xml.etree import ElementTree

from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "results/hbf_boot_tests.json"
SETS = {"nand": ("tb_nand_full", "test_nand"),
        "misuse": ("tb_nand_full", "test_nand"),
        "full": ("tb_nand_full", "test_nand_full"),
        "wrong": ("tb_nand_full", "test_nand_full"),
        "pair": ("tb_nand_pair", "test_nand_pair"),
        "speed": ("tb_nand_pair", "test_nand_pair"),
        "boot": ("tb_hbf_boot", "test_hbf_boot"),
        "time": ("tb_hbf_boot", "test_hbf_boot_time"),
        "therm": ("tb_hbf_therm", "test_hbf_therm")}
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME",
        "-Wno-MULTIDRIVEN", "-Wno-SYNCASYNCNET"]          # the last two for the assertions of rules/run.py
MISUSE = {"misuse": 10, "wrong": 6}             # cases in test_nand.py and in test_nand_full.py
HBF, HERE = "rtl/hbf", "tb/hbf_boot"
PKG = [f"{HBF}/hbf_pkg.sv", f"{HBF}/hbf_mgt_pkg.sv"]
SRC = {"tb_nand_full": PKG[1:] + [f"{HERE}/nand_full.sv", f"{HERE}/tb_nand_full.sv"],
       "tb_nand_pair": PKG[1:] + ["tb/hbf/nand_model.sv", f"{HERE}/nand_full.sv", f"{HERE}/tb_nand_pair.sv"],
       "tb_hbf_boot": PKG + ["rtl/hbf_ecc/bch_code_pkg.sv", "rtl/hbf_ecc/bch_enc.sv", "rtl/hbf_ecc/bch_dec_seq.sv", f"{HBF}/hbf_fifo.sv",
                             f"{HBF}/hbf_cmd.sv", f"{HBF}/hbf_pins.sv", f"{HBF}/hbf_boot_pkg.sv", f"{HBF}/hbf_boot_io.sv", f"{HBF}/hbf_boot_tab.sv", f"{HBF}/hbf_boot.sv", f"{HBF}/hbf_boot_dat.sv", f"{HBF}/hbf_therm.sv",
                             f"{HERE}/nand_full.sv", f"{HERE}/tb_hbf_boot.sv"],
       "tb_hbf_therm": PKG + [f"{HBF}/hbf_csr_pkg.sv", f"{HBF}/hbf_therm.sv", f"{HERE}/tb_hbf_therm.sv"]}


SHADOW = os.environ.get("SHADOW", "").split()     # finished netlists beside their RTL, every output compared in every cycle


def sources(top):
    return [ROOT / f for f in SRC[top]] + [Path(f) for f in SHADOW]     # lay/host/shadow.py makes them


def digest(files):
    """Of the code alone: another comment in the RTL changes no result."""
    code = lambda f: b" ".join(re.sub(rb"/\*.*?\*/|//[^\n]*", b" ", f.read_bytes(), flags=re.S).split()) if f.suffix == ".sv" else f.read_bytes()
    return hashlib.sha256(b"".join(map(code, files))).hexdigest()[:8]


def scripts(module):
    """The test and what it imports from the two folders of tests."""
    out, todo = [], [module]
    while todo:
        name = todo.pop(0)
        f = next((p for p in (ROOT / HERE / f"{name}.py", ROOT / f"tb/hbf/{name}.py") if p.exists()), None)
        if f and f not in out:
            out.append(f)
            todo += re.findall(r"^(?:import|from) (\w+)", f.read_text(), re.M)
    return out


def command(*names):
    return " ".join([f"{k}={shlex.quote(os.environ[k])}" for k in names if k in os.environ] + ["python", f"{HERE}/run.py", *sys.argv[1:]])


def results(xml):
    """{test: passed, failed, skipped or known}, simulated ns. known: a test of a known fault has found it (known_* in test_hbf_boot.py), which
    the simulator's list calls passed; if it does not find it any more it has failed there, and here. A scene of a test: "cuts scene=stop"."""
    tests, ns = {}, 0
    for t in ElementTree.parse(xml).iter("testcase"):
        tests[t.get("name").replace("/", " ")] = next((s for tag, s in (("failure", "failed"), ("error", "failed"), ("skipped", "skipped"))
                                     if t.find(tag) is not None), "known" if t.get("name").startswith("known_") else "passed")
        ns += sum(float(p.get("value")) for p in t.iter("property") if p.get("name") == "sim_time_duration")
    return tests, ns


def circuit(top):
    """{file: md5} of the parts under test, as the notes and the news of the layout name them."""
    return {f.name: hashlib.md5(f.read_bytes()).hexdigest()[:8] for f in sources(top) if re.match(r"hbf_(boot|therm)", f.name)}


def keep(passed, failed, made_from, ns=None):
    """One line per command in the list of tests."""
    row = {"passed": passed, "failed": failed, "sources": made_from}
    if md5 := circuit(SETS[sys.argv[1]][0]):
        row["md5"] = md5
    if ns:
        row["simulated_ns"] = round(ns)
    with open(RES, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        rows = json.loads(f.read() or "{}")
        rows[command("SEED", "CASE")] = row
        f.truncate(0)
        f.write("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n")


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    top, module = SETS[kind]
    if module == "test_nand":
        params["TIED"] = "1"                    # the test does not know the new pins
    tag = "_".join([top.removeprefix("tb_")] + [f"{k}{v}" for k, v in params.items()])
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_boot")) / tag
    build.mkdir(parents=True, exist_ok=True)
    lock = open(build / "lock", "w")            # a second run in the same folder waits, they share the log files
    fcntl.flock(lock, fcntl.LOCK_EX)
    r = get_runner("verilator")
    vlt = build / "public.vlt"                  # only the bench itself is visible to Python, see tb/run.py
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{top}" -var "*"\n')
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
    sys.path[1:1] = [str(ROOT / "tb/hbf"), str(ROOT / "tb")]    # the simulator looks for the tests where this script would
    env = {"RESULTS": str(ROOT / "results"), "COMMAND": command(), "SOURCES": made_from, "WORK": str(build), "KIND": kind,
           "HBF_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    seeds = [int(s) for s in os.environ.get("SEED", "1").split("-")]
    plus = [f"+verilator+rand+reset+{0 if SHADOW else 2}"] + os.environ.get("PLUS", "").split()
    if kind in ("nand", "misuse", "full", "wrong"):
        mem = build / "mem.hex"                 # contents for the test of +mem=
        rng = random.Random(1)
        mem.write_text("".join(f"{rng.getrandbits(512):0128x}\n" for _ in range(1 << 14)))
        env |= {"MEM_FILE": str(mem)}
        plus += [f"+mem={mem}", f"+nandlog={build}/nand.log"]
    case = os.environ.get("CASE")
    if kind not in MISUSE:
        passed, failed, known, total = 0, [], [], 0
        for seed in range(seeds[0], seeds[-1] + 1):
            xml = build / f"{kind}.xml"
            xml.unlink(missing_ok=True)
            r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, extra_env=env, seed=seed, test_filter=case,
                   results_xml=str(xml), plusargs=plus + [f"+verilator+seed+{seed}"])
            tests, ns = results(xml)
            passed, total = passed + sum(s == "passed" for s in tests.values()), total + ns
            failed += [f"{t}, seed {seed}" for t, s in tests.items() if s == "failed"]
            known += [f"{t} (known fault, round two), seed {seed}" for t, s in tests.items() if s == "known"]
        if not os.environ.get("PLUS") and (not case or len(seeds) > 1):
            keep(passed, failed + known, made_from, total)      # a known fault is no success, whoever counts
        sys.exit(not (passed or known) or bool(failed))
    caught, n_all = 0, MISUSE[kind]
    for n in range(n_all):                      # the simulation must die, with a message of the model
        log = build / f"misuse{n}.log"
        try:
            r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, seed=seeds[0],
                   extra_env={**env, "MISUSE": str(n)}, results_xml=str(build / "misuse.xml"), log_file=str(log), test_filter="misuse")
        except (SystemExit, RuntimeError):
            pass
        lines = [s for s in log.read_text().splitlines() if "nand_full:" in s]
        caught += bool(lines)
        print(f"misuse {n}: {lines[0].split('nand_full:')[1].strip() if lines else 'NOT NOTICED'}")
    print(f"{caught} of {n_all} misuses noticed")
    keep(caught, n_all - caught, made_from)
    sys.exit(caught != n_all)


if __name__ == "__main__":
    main()
