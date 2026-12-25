#!/usr/bin/env python3
"""Build and run one test configuration of the base-die ECC with Verilator + cocotb.

  python tb/hbf_ecc/run.py func                         encoder and decoder against bch_ref.py
  python tb/hbf_ecc/run.py func HOLD=0                  the same, late stages load every word
  python tb/hbf_ecc/run.py func TAG_W=3                 another tag width
  python tb/hbf_ecc/run.py stat W=7 WORDS=1000000 SEED=1      exactly W wrong cells, checked in SV
  python tb/hbf_ecc/run.py stat MODE=1 P=3e-3 WORDS=1000000   every cell wrong with probability P
  python tb/hbf_ecc/run.py ind [HOLD=0] [TAG_W=3] [WORDS=n] [SEED=s]   second bench and reference in C++
                                                       (ind_bench.cpp), writes results/ecc_ind.json
TESTS=a,b runs only those tests. For stat, MW wrong marker cells (mode 0) and NAME, a suffix
of the result file, are optional; its settings are ports, so all stat runs share one build.
For ind, STOP=1 ends the run after the first test with a wrong answer, and GATES=<folder> takes
the netlists written by gates.sh instead of the RTL.
Environment as in tb/run.py: BUILD_ROOT, JOBS, SIM_OPT; ALWAYS=1 rebuilds even when the build
looks up to date.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
SETS = {"func": ("tb_ecc", "test_ecc", True),
        "stat": ("tb_ecc_stat", "test_ecc_stat", False)}     # top, test module, HDL parameters
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]


def ind(params):
    """Verilated encoder and decoder driven by a C++ program, without cocotb: some 10^4 words a second."""
    hdl = {k: params.pop(k) for k in ("TAG_W", "HOLD") if k in params}
    tag = "_".join(["ind"] + [f"{k}{v}" for k, v in hdl.items()])
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / tag
    build.mkdir(parents=True, exist_ok=True)
    gates = os.environ.get("GATES")            # folder with bch_enc.v and bch_dec.v after synthesis
    rtl = ROOT / "rtl/hbf_ecc"
    src = [rtl / "bch_code_pkg.sv"] + ([rtl / "bch_enc.sv", rtl / "bch_dec.sv"] if not gates else sorted(Path(gates).glob("*.v")))
    opt = os.environ.get("SIM_OPT", "-O2")      # for the model only; its slow half runs once, at the start
    subprocess.run(["verilator", "--cc", "--exe", "--build", "-j", os.environ.get("JOBS", "0"), "-O3", "--assert",
                    *(WARN if not gates else ["-Wno-fatal", "-Wno-lint", "-Wno-style", "+define+GATES"]),
                    "--x-initial", "unique", "--top-module", "tb_ecc_ind", *(f"-G{k}={v}" for k, v in hdl.items()),
                    "-CFLAGS", f"-std=c++17 -I{HERE}",
                    # small files, compiled one by one: with OBJCACHE=ccache a planted bug costs one or two of them
                    "--output-split", "5000", "-MAKEFLAGS", f"VM_PARALLEL_BUILDS=1 OPT_FAST={opt} OPT_SLOW=-O0",
                    "--Mdir", str(build), "-o", "ind_bench",
                    *map(str, src), str(HERE / "tb_ecc_ind.sv"), str(HERE / "ind_bench.cpp")], check=True,
                   stdout=subprocess.DEVNULL)
    part = build / "out.json"
    part.unlink(missing_ok=True)
    args = [f"{k}={v}" for k, v in {"TESTS": os.environ.get("TESTS", ""), "STOP": os.environ.get("STOP", ""),
                                     "TAG_W": hdl.get("TAG_W", 8), **params}.items()]
    code = subprocess.run([str(build / "ind_bench"), *args, f"OUT={part}"]).returncode
    if part.exists():
        path = ROOT / "results/ecc_ind.json"
        path.parent.mkdir(exist_ok=True)
        allr = json.loads(path.read_text()) if path.exists() else {}
        name = "_".join([tag] + (["gates"] if gates else []) + [f"{k}{v}" for k, v in params.items()])
        allr.setdefault(name, {}).update(json.loads(part.read_text()))
        path.write_text(json.dumps(allr, indent=1) + "\n")
    sys.exit(code)


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    if kind == "ind":
        ind(params)
    top, module, hdl = SETS[kind]
    tag = "_".join([kind] + [f"{k}{v}" for k, v in params.items()]) if hdl else kind
    name = os.environ.get("NAME")
    result = "_".join([kind] + [f"{k}{v}" for k, v in params.items()] + ([name] if name else []))
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / tag
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    build.mkdir(parents=True, exist_ok=True)
    r = get_runner("verilator")
    # cocotb makes every signal public, which stops Verilator from optimising.
    # The tests only touch the bench's own signals, so expose that module alone.
    vlt = build / "public.vlt"
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{top}" -var "*"\n')
    commands = r._build_command
    jobs = os.environ.get("JOBS")              # compiler processes, default all cores
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                                 for i, a in enumerate(c)] for c in commands()]
    rtl = ROOT / "rtl/hbf_ecc"
    src = [rtl / "bch_code_pkg.sv", rtl / "bch_enc.sv", rtl / "bch_dec.sv", HERE / f"{top}.sv"]
    r.build(sources=src, hdl_toplevel=top, build_dir=build,
            parameters={k: int(v) for k, v in params.items()} if hdl else {},
            build_args=WARN + ["--assert", "-O3", "-CFLAGS", os.environ.get("SIM_OPT", "-O2")],
            always=bool(os.environ.get("ALWAYS")))
    env = {"PYTHONPATH": str(HERE), "RESULTS": str(out), "TAG": result, "WORK": str(build),
           "HBF_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    tests = os.environ.get("TESTS")
    r.test(hdl_toplevel=top, test_module=module, build_dir=build, extra_env=env,
           testcase=tests.split(",") if tests else None, results_xml=str(build / "results.xml"))


main()
