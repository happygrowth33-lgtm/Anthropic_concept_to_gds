#!/usr/bin/env python3
"""Performance of one complete channel in RTL, both dies, with the shapes of the real models and the HBM4 model: tb_perf.sv.

  python tb/perf/run.py lint                          what the tools say about the files of this folder
  python tb/perf/run.py build                         the simulator, in the size of the product; needed once
  python tb/perf/run.py run MODEL=m4 LAYERS=3 ...     one run, a line of results/perf_channel.json; several runs with / between them share one start of the two dies
  python tb/perf/run.py show                          the stored runs, every value; beside the calculated ones: compare.py

Settings of a run (NAME=value): see test_perf.py. Settings of the build: CLOCKS=2 (a clock for each die), PLANES=<log2>, ...: parameters of tb_perf.
BUILD_ROOT, RESULTS, JOBS and SIM_OPT as in the other runners.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(1, str(ROOT / "tb/hbf_die"))
spec = importlib.util.spec_from_file_location("die_run", ROOT / "tb/hbf_die/run.py")
die = importlib.util.module_from_spec(spec)
spec.loader.exec_module(die)                            # the lists of files of the base die are kept there

TOP = "tb_perf"
AOU = die.AOU
# Two blocks that do nothing but arithmetic stand in as programs with the same answer in the same cycle, otherwise a build and every run take several times as long. TILE=rtl, DEC=rtl: the circuits.
REAL_TILE = os.environ.get("TILE") == "rtl"             # else tile/tile_fast.sv, compared with the circuit in every cycle by tile/run_tile.sh
REAL_DEC = os.environ.get("DEC") == "rtl"               # else tb/hbf/bch_dec_sw.sv, the decoder of the error correction that tb/hbf_ecc and tb/hbf use as second opinion
PARAMS = ("CLOCKS", "PL_LG", "BLK_LG", "LB_W", "SPARES", "STAGES", "MEM_LG", "ROWS")
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "-Wno-SYNCASYNCNET", "-Wno-MULTITOP"]
ARGS = ["--timescale", "1ps/1ps", "--timing", "--no-sched-zero-delay", "--assert", "--unroll-count", "48"]
DEFINES = {"HBF_CDC_RANDOM": 1, "ASSERTION_ON": 1}
# Compiled once, however often they stand in the design.
SHARED = ["npu_flash_end", "npu_strip", "npu_rd_lane", "npu_act_seg", "npu_edge_a", "npu_mid_core", "npu_edge_b", "npu_hbm_end", "npu_disp", "eng_fadd", "vec_fix2f", "swiglu_lane",
          "mac_tile_fp4_core", "pe_row_fp4", "ucie_adapter_wrap", "hbf_base_die_ch", "bch_dec", "bch_enc", "hbf_rd_port", "hbf_rd_dir", "hbf_rd_plane", "hbf_scr",
          "phy_model", "phy_two", "nand_full", "hbm4_pc", "hbm_ctrl_ram", "perf_hbm"]
# Copies with these texts changed stand in the build; rtl/ and tb/ stay as they are.
CHANGED = {
    # The core dies are full from the start: every 64-byte word is a random one from the file +mem=, XORed with its own address, instead of only one of the two.
    "tb/hbf_boot/nand_full.sv": [
        ("cfg_use_mem ? mem[m] : {16{x}} ^ pat0;", "mem[m] ^ {16{x}} ^ pat0;"),
        ("cfg_use_mem ? memp[m]\n                                      : par0 ^", "memp[m] ^ par0 ^")],
    # A start without saved tables takes every block for blank and answers reads of it with "erased". The experts were written the day before: the tables say so, as
    # they would after a loading of saved ones.
    "rtl/hbf/hbf_boot_tab.sv": [
        ("m_new.blank   = 1'b1;", "m_new.blank   = 1'b0;\n        m_new.next    = NEXT_W'(PAGES);"),
        ("localparam int NT   = 1 << TP_LG;", "localparam int NT   = 1 << TP_LG;\n    localparam int PAGES = 1024;")],
}


def sources(there):
    rtl = ROOT / "rtl"
    pkg = rtl / "engine/eng_pkg.sv"
    base = [f for f in die.link_core() if f.stem != "hbf_link_host"] + die.ADAPTER + [rtl / "ram_1r1w.sv", *die.flash_channel(), *die.MINE]
    npu = [pkg] + [f for f in sorted((rtl / "engine").glob("*.sv")) if f.stem not in ("eng_pkg", "eng_channel", "expert_engine")]
    npu += sorted((rtl / "vec").glob("*.sv")) + [rtl / f"{n}.sv" for n in ("hbf_rd_lane_ctl", "hbf_rd_lane_dp", "hbf_rd_lane", "npu_ramfifo", "weight_stage_ctl")]
    npu += [rtl / f"{n}.sv" for n in ("pe_row_fp4", "pe_group_fp4", "mac_tile_fp4")] if REAL_TILE else [HERE / "tile/tile_fast.sv"]
    npu += [f for f in sorted((rtl / "npu").glob("*.sv")) if f.stem != "npu_channel"] + sorted((rtl / "link").glob("npu_*.sv"))
    hbm = [rtl / "hbm/hbm_pkg.sv"] + [f for f in sorted((rtl / "hbm").glob("*.sv")) if f.stem != "hbm_pkg"] + [ROOT / f"tb/hbm/{n}.sv" for n in ("hbm4_pkg", "hbm4_cfg_pkg", "hbm4_pc", "hbm4_phy")]
    models = [ROOT / "tb/hbf_die/phy_model.sv", TWO / "phy_two.sv", ROOT / "tb/hbf_boot/nand_full.sv"]
    if not REAL_DEC:
        base = [ROOT / "tb/hbf/bch_dec_sw.sv" if f.stem == "bch_dec" else f for f in base if f.stem != "bch_root"]
    src = [ROOT / "tb/hbf_die/lint.vlt", HERE / "lint.vlt"] + base + npu + hbm + models + [HERE / f"{n}.sv" for n in ("perf_pkg", "perf_hbm", "tb_perf")]
    for name, texts in CHANGED.items():
        text = (ROOT / name).read_text()
        for old, new in texts:
            assert text.count(old) == 1, f"{name} has changed: {old!r} stands there {text.count(old)} times"
            text = text.replace(old, new)
        copy = there / Path(name).name
        if not copy.exists() or copy.read_text() != text:
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_text(text)
        src = [copy if f == ROOT / name else f for f in src]
    return src


TWO = ROOT / "tb/two_die" if (ROOT / "tb/two_die/phy_two.sv").exists() else HERE        # the PHYs with two clocks belong to the bench of both dies


def includes():
    return [AOU / "AXI4MUX_3X1", AOU / "LIB/ASYNC_APB_BRIDGE"]


def lint(params):
    with tempfile.TemporaryDirectory() as folder:
        p = subprocess.run(["verilator", "--lint-only", *WARN, *ARGS, "-Wno-fatal", "-Wno-TIMESCALEMOD", "--top-module", TOP, *(f"-D{k}={v}" for k, v in DEFINES.items()),
                            *(f"-G{k}={v}" for k, v in params.items()), *(f"+incdir+{i}" for i in includes()), *map(str, sources(Path(folder)))], capture_output=True, text=True)
    said = re.findall(r"^%(?:Warning|Error).*(?:\n(?!%).*)*", p.stderr, re.M)
    mine = [s for s in said if "/tb/perf/" in s.splitlines()[0] or s.startswith("%Error")]
    print("\n".join(mine))
    print(f"lint: {len(mine)} messages about this folder or errors, {len(said) - len(mine)} warnings about other files, return code {p.returncode}")
    return len(mine) or p.returncode


def build_dir(params):
    return Path(os.environ.get("BUILD_ROOT", ROOT / "build/perf")) / "_".join(["perf"] + [f"{k}{v}" for k, v in params.items()] + ([os.environ["NAME"]] if os.environ.get("NAME") else []))


def make(params):
    build = build_dir(params)
    build.mkdir(parents=True, exist_ok=True)
    r = get_runner("verilator")
    vlt = build / "public.vlt"                          # cocotb needs only the ports of the bench
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{TOP}" -var "*"\n' + "".join(f'no_inline -module "{m}"\n' for m in SHARED if REAL_TILE or m != "pe_row_fp4"))
    commands, jobs = r._build_command, os.environ.get("JOBS")
    speed = [f"OPT_FAST={os.environ.get('SIM_OPT', '-O1 -march=native -ftree-vectorize')}", "OPT_SLOW=-O0", "OPT_GLOBAL=-O1"]
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a for i, a in enumerate(c)] + (speed if c[0] == "make" else [])
                                for c in commands()]
    r.build(sources=sources(build / "changed"), includes=includes(), hdl_toplevel=TOP, build_dir=build, parameters=params, always=True, defines=DEFINES,
            build_args=WARN + ARGS + ["-O3", "--x-assign", "fast", "--x-initial", "fast", "--output-split", "20000", "-CFLAGS", "-fcoroutines"] + ([] if REAL_TILE else [str(HERE / "tile/tile_fast.cpp")])
            + os.environ.get("VLT_ARGS", "").split())
    if not os.environ.get("KEEP"):
        for end in ("o", "cpp", "a", "gch", "d"):       # some 300 MB that nobody needs once the simulator is linked
            for f in build.glob(f"*.{end}"):
                f.unlink()


def simulate(params, sets):
    build = build_dir(params)
    for s in sets:
        s.setdefault("AS", "_".join(f"{k}{v}" for k, v in s.items()))
    first, runs = sets[0], Path(os.environ.get("WORK_ROOT", build))
    work = runs / f"start_{first['AS']}"
    for f in [work] + [runs / f"run_{s['AS']}" for s in sets]:
        shutil.rmtree(f, ignore_errors=True)
    work.mkdir(parents=True)
    out = Path(os.environ.get("RESULTS", ROOT / "results"))
    lg = int(params.get("MEM_LG", 12))
    table = np.random.default_rng(20261226).integers(0, 1 << 32, (1 << lg, 16), dtype=np.uint32)        # the random part of the contents of the flash
    np.save(work / "table.npy", table)
    (work / "mem.hex").write_text("\n".join("".join(f"{v:08x}" for v in row[::-1]) for row in table) + "\n")
    env = {"WORK": str(work), "RUNS": str(runs), "RESULTS": str(out), "PERF_PARAMS": ",".join(f"{k}={v}" for k, v in params.items()), "SETS": json.dumps(sets),
           "ENG_PARAMS": ""}                            # test_dispatch, from which two functions come, wants to see it
    for p in ("tb", "tb/vec", "tb/engine", "tb/perf"):  # the runner hands sys.path to the simulation
        sys.path.insert(1, str(ROOT / p))
    at_start = ("K_SHARE", "K_SEQ", "BIN", "PIN_RATE", "PRESET", "ASSERT", "SEED", "LAT")                # read once, at the start of the simulator
    for k in at_start:
        assert len({s.get(k) for s in sets if "OF" not in s or k in s}) == 1, f"runs that share a start need the same {k}"
    seed = int(first.get("SEED", 1))
    plus = [f"+work={work}", f"+mem={work}/mem.hex", f"+verilator+seed+{seed}", *os.environ.get("PLUS", "").split()]
    plus += [f"+{k.lower()}={first[k]}" for k in at_start[:5] if k in first] + (["+noassert"] if first.get("ASSERT") == "0" else [])
    get_runner("verilator").test(hdl_toplevel=TOP, hdl_toplevel_lang="verilog", test_module=os.environ.get("MODULE", "test_perf"), build_dir=build, seed=seed, extra_env=env,
                                 plusargs=plus, results_xml=str(work / "results.xml"), log_file=os.environ.get("LOG"))
    done, failed = get_results(work / "results.xml")
    return 0 if done and not failed else 1


def main():
    kind = sys.argv[1]
    sets = [dict(a.split("=", 1) for a in part.split("\0") if a) for part in "\0".join(sys.argv[2:]).split("/\0")]
    params = {k: int(sets[0].pop(k)) for k in list(sets[0]) if k in PARAMS}
    if kind == "lint":
        return lint(params)
    if kind == "build":
        make(params)
        return 0
    if kind == "run":
        return simulate(params, sets)
    if kind == "show":
        print(json.dumps(json.loads((Path(os.environ.get("RESULTS", ROOT / "results")) / "perf_channel.json").read_text()), indent=1))
        return 0
    sys.exit(f"unknown: {kind}")


if __name__ == "__main__":
    sys.exit(main())
