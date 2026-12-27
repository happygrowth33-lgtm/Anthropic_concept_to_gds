#!/usr/bin/env python3
"""Build and run the tests of both dies of one flash stack in one simulation, with Verilator + cocotb: the engine of the compute die with real
strips (npu_flash_end, npu_strip), the whole base die, the die-to-die link between them.

  python tb/two_die/run.py lint [faults|speed]        what the tools say about the files of this folder and the changed ones
  python tb/two_die/run.py small                      two channels, small dies, real arithmetic: all tests of test_two.py
  python tb/two_die/run.py faults                     the same scenes with the faults of faults.py, one at a time; every one has to be found
  python tb/two_die/run.py speed                      128 planes, the engine in the size of the product, no arithmetic: test_two_speed.py
  python tb/two_die/run.py list                       names of the tests

  TESTCASE=<name>,...         some tests only
  SEED=<n> or <a>-<b>         other random numbers, one run after the other
  FAULT=<n> or <a>-<b>        some faults only, 0: the scenes without any
  REUSE=1                     run what was built before      BUILD_ONLY=1   build and stop
  PLUS=<plusargs>             handed to the simulator
  PATCH=<file>                build with this patch in the circuits (copies, rtl/ stays as it is); give the build a name of its own with NAME=<word>
BUILD_ROOT, RESULTS, JOBS (also the number of faults at a time) and SIM_OPT as in the other runners. What passed and what the tests said is kept in RESULTS: two_die_tests.json, two_die_faults.json.
"""
import fcntl
import importlib.util
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(1, str(ROOT / "tb/hbf_die"))
spec = importlib.util.spec_from_file_location("die_run", ROOT / "tb/hbf_die/run.py")
die = importlib.util.module_from_spec(spec)
spec.loader.exec_module(die)                            # the lists of files of the base die are kept there
sys.path.insert(1, str(HERE))
import faults                                           # noqa: E402

TOP = "tb_two"
AOU = die.AOU
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "-Wno-SYNCASYNCNET", "-Wno-MULTITOP"]
ARGS = ["--timescale", "1ps/1ps", "--timing", "--no-sched-zero-delay", "--assert", "--unroll-count", "48"]
# Compiled once, however often they stand in the design.
SHARED = ["npu_flash_end", "npu_strip", "npu_rd_lane", "npu_act_seg", "npu_edge_a", "npu_mid_core", "npu_edge_b", "npu_hbm_end", "eng_fadd", "vec_fix2f", "swiglu_lane",
          "mac_tile_fp4_core", "pe_row_fp4", "ucie_adapter_wrap", "hbf_base_die_ch", "bch_dec", "bch_enc", "hbf_rd_port", "hbf_rd_dir", "hbf_rd_plane", "hbf_scr",
          "phy_two", "two_dies", "flash_side"]
PRODUCT = dict(ROWS=32, XA_W=12, PART_LG=7, HA_W=20, HAD_W=24, FIFO_LG=9, BUF_LG=5)     # of the engine, see tb/engine/run.py
HELPERS = {"test_two": ["two"], "test_two_faults": ["test_two", "two", "faults"], "test_two_speed": ["two"]}
SETTINGS = ("SOC_PACKAGE", "PATCH", "FAULT", "PLUS", "MODEL", "EXPERTS", "LAYERS", "SKIP", "ROUTE", "TR", "TRDY", "RBER")      # what else decides about a run
KINDS = {"small": ("test_two", {}), "faults": ("test_two_faults", {}), "speed": ("test_two_speed", dict(PL_LG=7, BLK_LG=8, LB_W=2, SPARES=1, IMG_LG=14, STORE_LG=4, **PRODUCT))}


def sources(kind="small"):
    pkg = ROOT / "rtl/engine/eng_pkg.sv"
    base = [f for f in die.link_core() if f.stem != "hbf_link_host"] + die.ADAPTER + [ROOT / "rtl/ram_1r1w.sv", *die.flash_channel(), *die.MINE]
    npu = [pkg] + [f for f in sorted((ROOT / "rtl/engine").glob("*.sv")) if f != pkg and f.stem != "eng_channel"]
    npu += [f for d in ("rtl/vec", "rtl", "rtl/npu") for f in sorted((ROOT / d).glob("*.sv")) if f.stem != "ram_1r1w"]
    npu += sorted((ROOT / "rtl/link").glob("npu_*.sv"))
    models = [ROOT / f"tb/{n}.sv" for n in ("hbf_ch_model", "hbm_model", "engine/tb_engine", "ucie/adapter/link_rules", "hbf_die/phy_model")]
    # the last one of the models switches loops on and off for all that comes behind it
    mine = [HERE / f"{n}.sv" for n in ("strip", "phy_two", "flash_side")]
    src = [ROOT / "tb/hbf_die/lint.vlt"] + base + npu + models + mine + [HERE / "dies.sv", HERE / "tb_two.sv", ROOT / "tb/hbf_boot/nand_full.sv"]
    if kind == "speed":                                 # as in tb/engine/run.py: stand-ins with the timing of the originals
        src = [f for f in src if f.name not in ("pe_row_fp4.sv", "mac_tile_fp4.sv", "swiglu_q4.sv", "hbm_model.sv")] + [ROOT / "tb/engine/fast_models.sv"]
    return src


def patched(there, patch):
    """Copies in the folder `there` of the files that a proposed patch changes, with the patch in them. rtl/ stays as it is."""
    names = re.findall(r"^\+\+\+ b/rtl/(\S+)", Path(patch).read_text(), re.M)
    for n in names:
        (there / n).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / "rtl" / n, there / n)
    subprocess.run(["patch", "-p2", "-d", str(there), "-i", str(Path(patch).resolve())], check=True)
    return names


def replaced(src, there, names):
    """The list of sources with some files of rtl taken from the folder `there`."""
    copies = {(ROOT / "rtl" / n).resolve(): there / n for n in names}
    return [copies.pop(Path(f).resolve(), f) for f in src], copies


def files(kind, build):
    """The sources of a build, with the copies that it needs in its folder."""
    src, there, names = sources(kind), build / "changed" / "rtl", []
    if os.environ.get("SOC_PACKAGE") == "1":
        sys.path.insert(1, str(ROOT / "tb/soc"))
        from package_sources import package_sources
        src = package_sources(src, build)
    shutil.rmtree(there, ignore_errors=True)
    if os.environ.get("PATCH"):
        names += patched(there, os.environ["PATCH"])
    if kind == "faults":
        names += faults.plant(there)
        src = src[:1] + [there / "bug.sv"] + src[1:]
    src, rest = replaced(src, there, names)
    if names:
        print("changed in this build:", *sorted(set(names)), "- not part of it:", *rest)
    return src


def includes():
    return [AOU / "AXI4MUX_3X1", AOU / "LIB/ASYNC_APB_BRIDGE"]


DEFINES = {"HBF_CDC_RANDOM": 1, "ASSERTION_ON": 1}


def lint(kind, params, build):
    p = subprocess.run(["verilator", "--lint-only", *WARN, *ARGS, "-Wno-fatal", "-Wno-TIMESCALEMOD", "--top-module", TOP, *(f"-D{k}={v}" for k, v in DEFINES.items()),
                        *(f"-G{k}={v}" for k, v in params.items()), *(f"+incdir+{i}" for i in includes()), *map(str, files(kind, build))], capture_output=True, text=True)
    said = re.findall(r"^%(?:Warning|Error).*(?:\n(?!%).*)*", p.stderr, re.M)
    print("\n".join(said))
    print(f"lint {kind}: failed: {f'{len(said)} messages' if said else p.stderr[-2000:] if p.returncode else 'none'}")
    return int(p.returncode != 0 or bool(said))


def tests(module="test_two"):
    return re.findall(r"@cocotb\.test\(.*?\)\nasync def (\w+)", (HERE / f"{module}.py").read_text())


def numbers(name, default):
    a = [int(s) for s in os.environ.get(name, default).split("-")]
    return range(a[0], a[-1] + 1)


def make(kind, params, build):
    r = get_runner("verilator")
    vlt = build / "public.vlt"                          # the tests touch only the ports of the bench
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{TOP}" -var "*"\n' + "".join(f'no_inline -module "{m}"\n' for m in SHARED)
                   + 'public_flat_rw -module "bug_switch" -var "n"\n' * (kind == "faults"))
    commands, jobs = r._build_command, os.environ.get("JOBS")
    speed = [f"OPT_FAST={os.environ.get('SIM_OPT', '-O2')}", "OPT_SLOW=-O0", "OPT_GLOBAL=-O1"]      # half of the text runs once only
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a for i, a in enumerate(c)] + (speed if c[0] == "make" else [])
                                for c in commands()]
    src = files(kind, build)
    r.build(sources=src, includes=includes(), hdl_toplevel=TOP, build_dir=build, parameters=params, always=True, defines=DEFINES,
            build_args=WARN + ARGS + ["-O3", "--x-assign", "unique", "--x-initial", "unique", "--output-split", "20000", "-CFLAGS", "-fcoroutines"])
    (build / "made_from").write_text(die.digest(src))
    for end in ("o", "cpp", "a", "gch", "d"):           # some 300 MB that nobody needs once the simulator is linked
        for f in build.glob(f"*.{end}"):
            f.unlink()


def full_flash(work, params, seed):
    """Core dies that were written the day before: 2**14 random words again and again in all blocks, and a copy of the block tables as an orderly stop leaves it."""
    sys.path[1:1] = [str(ROOT / "tb/hbf"), str(ROOT / "tb/hbf_boot")]                           # there is a second ref.py for the arithmetic
    import ref_boot as rb
    del sys.path[1:3]
    rng, sz = random.Random(seed), rb.Sizes(*(int(params[k]) for k in ("PL_LG", "BLK_LG", "LB_W", "SPARES")))
    (work / "mem.hex").write_text("\n".join(f"{rng.getrandbits(512):0128x}" for _ in range(1 << 14)) + "\n")
    full = [rb.pack(dict(next=1 << sz.blk_lg, phys=b), rb.MAP) for b in range(sz.h)]
    state = [rb.pack(dict(state=rb.TABLE if b == sz.t else rb.USED if b < sz.h else rb.FREE), rb.PHY) for b in range(sz.t + 1)]
    cells = rb.cells_of(sz, rb.entries_of(sz, {p: (full, state) for p in range(sz.np)}), 1, 1)
    with open(work / "image.txt", "w") as image:                                                # page, pair of words, their cells
        for plane in 0, 1:
            for k in range(0, len(cells), 2):
                image.write(f"{sz.page(sz.t, k // 64, plane):x} {k % 64 // 2:x} {cells[k + 1] << 576 | cells[k]:0288x}\n")
    return [f"+mem={work}/mem.hex", f"+image={work}/image.txt"]


def simulate(build, module, params, test, seed):
    """One test in a process of its own, so that an assertion ends only this one. Has it passed, and what has it said (two.Two.log)?"""
    os.environ["SEED"] = str(seed)                      # tb/vec/streams.py reads it as well
    out = Path(os.environ.get("RESULTS", ROOT / "results")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = build / f"{test}_{seed}_{os.getpid()}"       # the simulation runs in a folder of its own: files between tests and bench
    work.mkdir()
    xml, plus = work / "results.xml", full_flash(work, params, seed) if module == "test_two_speed" else []
    env = {"RESULTS": str(out), "STANDINS": str(int(module == "test_two_speed")), "ENG_PARAMS": ",".join(f"{k}={v}" for k, v in {"NCH": 2, **params}.items()), "WORK": "."}
    try:
        get_runner("verilator").test(hdl_toplevel=TOP, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, test_dir=work, seed=seed, extra_env=env,
                                     plusargs=["+work=.", "+verilator+rand+reset+2", f"+verilator+seed+{seed}", *plus, *os.environ.get("PLUS", "").split()],
                                     test_filter=rf"\.{test}(/|$)", results_xml=str(xml))
        done, failed = get_results(xml)
    except (SystemExit, RuntimeError):
        done, failed = 1, 1
    said = (work / "said.txt").read_text().splitlines() if (work / "said.txt").exists() else []
    if done and not failed:
        shutil.rmtree(work)
    return bool(done) and not failed, said


def made_from(build, module):
    """Check sums of the circuits in the simulator and of the tests."""
    return f"{(build / 'made_from').read_text()} with tests {die.digest([HERE / f'{m}.py' for m in [module, *HELPERS[module]]])}"


def keep(from_, command, test, seed, passed, seconds, said):
    """One entry per command, with the check sums of what it has run."""
    with open(Path(os.environ.get("RESULTS", ROOT / "results"), "two_die_tests.json"), "a+") as h:
        fcntl.flock(h, fcntl.LOCK_EX)
        h.seek(0)
        d = json.loads(h.read() or "{}")
        old = d.get(command, {})
        rows = old.get("tests", {}) if old.get("sources") == from_ else {}
        rows.setdefault(test, {})[f"seed {seed}"] = {"result": "passed" if passed else "FAILED", "seconds": round(seconds), "said": said}
        d[command] = {"sources": from_, "tests": rows}
        h.truncate(0)
        h.write(json.dumps(d, indent=1, sort_keys=True) + "\n")


def main():
    kind, own = sys.argv[1], dict(a.split("=") for a in sys.argv[2:] if "=" in a)
    checked = kind == "lint"
    if checked:
        kind = next((a for a in sys.argv[2:] if a in KINDS), "small")
    if kind == "list":
        print("\n".join(f"{m}: {n}" for m in dict.fromkeys(m for m, _ in KINDS.values()) for n in tests(m)))
        return 0
    module, params = KINDS[kind][0], {k: int(v) for k, v in {**KINDS[kind][1], **own}.items()}
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/two_die")) / "_".join([os.environ.get("NAME", kind)] + [f"{k}{v}" for k, v in own.items()])
    if checked:
        with tempfile.TemporaryDirectory() as folder:
            return lint(kind, params, Path(folder))
    build.mkdir(parents=True, exist_ok=True)
    if not os.environ.get("REUSE"):
        make(kind, params, build)
    if os.environ.get("BUILD_ONLY"):
        return 0
    for p in ("tb", "tb/vec", "tb/engine", "tb/two_die"):   # the runner hands sys.path to the simulation
        sys.path.insert(1, str(ROOT / p))
    names, seeds, bad = os.environ["TESTCASE"].split(",") if os.environ.get("TESTCASE") else tests(module), numbers("SEED", "1"), []
    settings = [f"{k}={Path(os.environ[k]).name if k == 'PATCH' else os.environ[k]}" for k in SETTINGS if os.environ.get(k)]
    command = " ".join([*settings, "python tb/two_die/run.py", kind, *(f"{k}={v}" for k, v in own.items())])
    for s, n in ((s, n) for s in seeds for n in names):
        t0, from_ = time.time(), made_from(build, module)
        passed, said = simulate(build, module, params, n, s)
        keep(from_, command, n, s, passed, time.time() - t0, said)
        bad += [f"{n} (seed {s})"] * (not passed)
    print(f"{kind}: {len(names)} tests, seeds {seeds[0]}..{seeds[-1]}, failed: {', '.join(bad) or 'none'}")
    return len(bad)


if __name__ == "__main__":
    sys.exit(main())
