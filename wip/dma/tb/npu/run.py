#!/usr/bin/env python3
"""Build and run the tests of the flash end of a channel strip (npu_flash_end) with Verilator + cocotb.

  python tb/npu/run.py model              behind the base die's end of the link stands a model of the flash channel: test_flash_end.py. The same without a word
  python tb/npu/run.py cells              there stand the real read path of the base die with its decoders and a model of the flash cells:
                                          test_flash_cells.py, once with each die repeating the reads that failed
  python tb/npu/run.py long               the same with 16,000 pages, of which 1 in 1,000 can only be read at another level: test_flash_long.py
  python tb/npu/run.py faults             the same with the planted faults of faults_cells.py, one after the other; every one has to be found

  TESTS=<name>,... some only, REUSE=1 the last build again, BUILD_ONLY=1, SEED=<n> or <n>-<m> other random numbers, FAULT=<n>,... some faults only
  DEFINES=LAYOUT_NUMBERS the times of the layout instead of the shortened ones
The base die's end comes from LINK, a copy of the repository with the files of the link engineer; ours are those of this tree.
BUILD_ROOT, JOBS and SIM_OPT as in the other runners. Verdicts are kept with the digest of their sources in RESULTS/flash_end_tests.json and flash_end_bugs.json
(results/ if RESULTS is not set)."""
import ast
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

import faults_cells

HERE, ROOT = Path(__file__).resolve().parent, Path(__file__).resolve().parents[2]
LINK = Path(os.environ.get("LINK", ROOT))
AOU = LINK / "third_party/tt-oca-harness-aou/RTL"
TOP = "tb_flash_end"
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "-Wno-SYNCASYNCNET"]
HBF = ["pkg", "mgt_pkg", "csr_pkg", "sbreg_pkg", "sync", "sync_iso", "sync_req", "sync_bus", "sbreg_mux", "sbreg_host", "sbreg", "base_die_fdi"]
READ = ["rr", "fifo", "ram_bw", "scr", "ecc_dec", "rd_port", "rd_xbar", "rd_plane", "rd_dir", "rd_sense", "rd_fill", "rd_core"]
NPU = ["npu_link_tx", "npu_rd_lane", "npu_wr_back", "npu_rd_core", "npu_flash_end"]
ONCE = ["npu_rd_lane", "ucie_adapter_wrap"]                     # used several times, compiled once
MODULE = {"model": "test_flash_end", "cells": "test_flash_cells", "long": "test_flash_long"}
ONCE_READ = ["bch_dec", "hbf_rd_port", "hbf_rd_dir", "hbf_rd_plane", "hbf_rd_fill", "hbf_rd_lane_ctl"]


def sources(cells):
    aou = [AOU / "packet_def_pkg.sv"] + sorted(p for p in AOU.rglob("*.*v") if p.stem in ("AOU_FDI_BRINGUP_CTRL", "AOU_TX_FDI_IF", "AOU_ACTIVATION_CTRL", "AOU_CORE_SFR", "AOU_SYNC_FIFO_NS1M"))
    link = [p for p in sorted((LINK / "rtl/link").glob("hbf_*.sv")) if p.stem not in ("hbf_link_host", "hbf_link_core")] + sorted((ROOT / "rtl/link").glob("npu_*.sv"))
    ucie = [ROOT / f"rtl/ucie/ucie_adapter{n}.sv" for n in ("_pkg", "_tx", "_rx", "_sb", "_lsm", "", "_wrap")]
    rest = [ROOT / f for f in ("rtl/ram_1r1w.sv", "rtl/engine/eng_fifo.sv", "rtl/hbf_rd_lane_ctl.sv", "rtl/hbf_rd_lane_dp.sv")]
    if cells:
        rest += [ROOT / f"rtl/hbf_ecc/{f}.sv" for f in ("bch_code_pkg", "bch_root", "bch_dec")] + [ROOT / f"rtl/hbf/hbf_{n}.sv" for n in READ]
    flash = [ROOT / f for f in (("tb/hbf/hbf_ch_real.sv", "tb/hbf/nand_model.sv") if cells else ("tb/hbf_ch_model.sv",))]       # the same module name and ports
    return (aou + [ROOT / f"rtl/hbf/hbf_{n}.sv" for n in HBF] + link + ucie + rest + [ROOT / f"rtl/npu/{n}.sv" for n in NPU] +
            flash + [HERE / "phy_model.sv", HERE / f"{TOP}.sv"])


def digest(files):
    """Of what the tools see, as in tb/hbf_die/run.py: a change of comments or of spaces at the end of a line does not make a result old."""
    h = hashlib.sha256()
    for f in files:
        text = f.read_text() if f.suffix == ".py" else re.sub(r"/\*.*?\*/|//[^\n]*", "", f.read_text(), flags=re.S)
        h.update("\n".join(s for line in text.splitlines() if (s := line.rstrip())).encode() + b"\0")
    return h.hexdigest()[:8]


def tests_of(kind):
    return [n.name for n in ast.parse((HERE / f"{MODULE[kind]}.py").read_text()).body if isinstance(n, ast.AsyncFunctionDef) and n.decorator_list]


def signed(kind):
    """What a verdict of today belongs to."""
    tests = ["test_flash_end"] if kind == "model" else [MODULE.get(kind, "test_flash_cells"), "test_flash_end", "faults_cells"]
    return f"{digest(sources(kind != 'model'))} with tests {digest([HERE / f'{n}.py' for n in tests])}"


def keep(file, command, row):
    out = Path(os.environ.get("RESULTS", ROOT / "results"))
    out.mkdir(parents=True, exist_ok=True)
    f = out / file
    rows = json.loads(f.read_text()) if f.exists() else {}
    rows[command] = {**row, "date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}
    f.write_text(json.dumps(dict(sorted(rows.items())), indent=1) + "\n")


def main():
    kind = sys.argv[1] if len(sys.argv) > 1 else "model"
    assert kind in (*MODULE, "faults"), f"unknown: {kind}"
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / {"model": "flash_end", "faults": "flash_cells_faults"}.get(kind, "flash_cells")
    build.mkdir(parents=True, exist_ok=True)
    made_from, stamp = signed(kind), build / "made_from"
    src = sources(kind != "model")
    if kind != "model":
        src = faults_cells.copies(src, ROOT, build / "changed", kind == "faults")
    r = get_runner("verilator")
    vlt = build / "public.vlt"                  # only the bench: a public signal costs an evaluation of all behind it
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{TOP}" -var "*"\n' + "".join(f'no_inline -module "{m}"\n' for m in ONCE + ONCE_READ * (kind != "model")))
    commands, jobs = r._build_command, os.environ.get("JOBS")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a for i, a in enumerate(c)] for c in commands()]
    defines = os.environ.get("DEFINES", "").split()
    if not os.environ.get("REUSE"):
        stamp.unlink(missing_ok=True)
        r.build(sources=[LINK / "tb/link/lint.vlt"] + src, hdl_toplevel=TOP, build_dir=build, always=True, defines={d: 1 for d in ["ASSERTION_ON", *defines]},
                build_args=WARN + ["--timescale", "1ns/1ps", "--assert", "-O3", "--unroll-count", "48", "--output-split", "20000", "-CFLAGS", os.environ.get("SIM_OPT", "-O2")])
        stamp.write_text(made_from.split()[0])
    if os.environ.get("BUILD_ONLY"): return
    if stamp.read_text().split()[0] != made_from.split()[0]: sys.exit("this build is made from other files than those of today: run it without REUSE")

    def run(module, test, seed, plus):
        """One test in a process of its own, because an assertion of the circuits ends the simulator. -> passed?, what it has measured"""
        work = build / "_".join([test, f"seed{seed}", *(p.strip("+").replace("=", "") for p in plus)])
        work.mkdir(exist_ok=True)
        for f in ("results.xml", "said.json"): (work / f).unlink(missing_ok=True)
        try:
            r.test(hdl_toplevel=TOP, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, test_dir=work, seed=seed, test_filter=rf"\.{test}$",
                   plusargs=["+verilator+rand+reset+2", f"+verilator+seed+{seed}", *plus, *os.environ.get("PLUS", "").split()], extra_env={"PYTHONPATH": str(HERE)}, results_xml=str(work / "results.xml"))
            done, failed = get_results(work / "results.xml")
        except (SystemExit, RuntimeError):
            done, failed = 1, 1
        return done == 1 and not failed, json.loads((work / "said.json").read_text()) if (work / "said.json").exists() else None

    first, _, last = os.environ.get("SEED", "1").partition("-")
    seeds, bad = range(int(first), int(last or first) + 1), []
    front = "".join(f"{k}={os.environ[k]!r} " if " " in os.environ[k] else f"{k}={os.environ[k]} " for k in ("DEFINES", "SEED", "PLUS") if os.environ.get(k))
    command = f"{front}python tb/npu/run.py {kind}"
    if kind != "faults":
        names, tests, said = tests_of(kind), {}, {}
        some = [n for n in names if n in os.environ.get("TESTS", ",".join(names)).split(",")]
        for seed in seeds:
            for host in {"cells": (0, 1), "long": (0,)}.get(kind, (None,)):         # register RDCFG, bit RETRY_HOST: 0, as after a reset, the base die repeats a read that failed; 1: the compute die
                for n in some:
                    good, value = run(MODULE[kind], n, seed, [] if host is None else [f"+retry_host={host}"])
                    where = f"seed {seed}" + ("" if host is None else f", the {'compute' if host else 'base'} die repeats")
                    tests.setdefault(n, {})[where] = "passed" if good else "failed"
                    if value is not None: said.setdefault(n, {})[where] = value
                    print(f"{n}, {where}: {'passed' if good else 'FAILED'} {'' if value is None else value}", flush=True)
                    if not good: bad.append(f"{n} ({where})")
        if some == names and LINK == ROOT:
            keep("flash_end_tests.json", command, {"sources": made_from, "passed": sum(v == "passed" for t in tests.values() for v in t.values()), "failed": bad, "tests": tests, **({"GB_per_s": said} if said else {})})
        print(f"{kind}: {len(some)} tests, seeds {seeds[0]}..{seeds[-1]}, failed: {', '.join(bad) or 'none'}")
        sys.exit(len(bad))
    some, found = [int(x) for x in os.environ.get("FAULT", "").split(",") if x] or range(1, len(faults_cells.FAULTS) + 1), []
    for n in sorted({t for _, t, *_ in faults_cells.FAULTS}):           # the switches themselves must do no harm
        if not run(MODULE["cells"], n, seeds[0], ["+fault=0", "+retry_host=1"])[0]: sys.exit(f"{n} fails without a fault")
    for n in some:
        what, test = faults_cells.FAULTS[n - 1][:2]
        good, value = run(MODULE["cells"], test, seeds[0], [f"+fault={n}", "+retry_host=1"])
        print(f"fault {n}, {what}: {'NOT found' if good else 'found'} by {test} {'' if value is None else value}", flush=True)
        (bad if good else found).append(what)
    if len(some) == len(faults_cells.FAULTS): keep("flash_end_bugs.json", command, {"sources": made_from, "found": found, "not_found": bad})
    print(f"{len(found)} of {len(some)} planted faults found")
    sys.exit(len(bad))


main()
