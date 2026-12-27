"""Build and run the connected miniature package with a single Verilator process."""
import argparse
import hashlib
import importlib.util
import os
import re
from pathlib import Path
import subprocess
import sys

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TOP = "tb_connected"


def runner(name, path):
    sys.path.insert(1, str(path))
    spec = importlib.util.spec_from_file_location(name, path / "run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build(r, b):
    ctl = runner("ctl_build", HERE.parent / "ctl")
    eng = runner("eng_build", HERE.parent / "eng")
    hbf = runner("hbf_build", ROOT / "tb/hbf_die")
    b.mkdir(parents=True, exist_ok=True)
    files, inc = ctl.files("die")
    src = list(dict.fromkeys([HERE / "connected_pkg.sv", *files, *eng.sources("engine", b),
                             *hbf.sources("package"), HERE / "connected_stack.sv", HERE / f"{TOP}.sv"]))
    inc += [hbf.AOU / "AXI4MUX_3X1", hbf.AOU / "LIB/ASYNC_APB_BRIDGE"]
    vlt = b / "connected.vlt"
    shared = """tb_ctl tb_eng npu_flash_end npu_strip npu_rd_lane npu_act_seg npu_edge_a npu_mid_core
                npu_edge_b npu_hbm_end eng_fadd vec_fix2f swiglu_lane mac_tile_fp4_core pe_row_fp4
                ucie_adapter_wrap hbf_base_die_ch bch_dec bch_enc hbf_rd_port hbf_rd_dir hbf_rd_plane
                hbf_scr npu_host npu_end eng_channel phy_model mesh_node net_model"""
    vlt.write_text("`verilator_config\n"
                   + "".join(f'no_inline -module "{m}"\n' for m in shared.split())
                   + "".join(f'public_flat_rw -module "{m}" -var "{v}"\n'
                             for m, vs in {"tb_ctl": "*", TOP: "opened pages beats",
                                           "net_model": "post count complete inbox"}.items() for v in vs.split()))
    commands = r._build_command
    opt = os.environ.get("SIM_OPT", "-O1")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else os.environ.get("JOBS", "2")
                                 if c[i-1] == "-j" else a for i, a in enumerate(c)]
                                + ([f"OPT_FAST={opt}", "OPT_SLOW=-O0"] if c[0] == "make" else [])
                                for c in commands()]
    defines = dict.fromkeys("RVFI DIE_MESH TILE HBF_STACK HBF_CDC_RANDOM ASSERTION_ON ENGINE_REAL CONNECTED".split(), 1)
    args = ctl.WARN + ctl.QUIET + ["--timescale", "1ns/1ps", "--timing", "--no-sched-zero-delay",
           "--assert", "-O3", "--unroll-count", "48", "--x-assign", "unique", "--x-initial", "unique",
           "--output-split", "20000", "-CFLAGS", "-std=gnu++20 -fcoroutines",
           "-MAKEFLAGS", f"OPT_FAST={opt} OPT_SLOW=-O0 OPT_GLOBAL=-O1"]
    digest = hashlib.sha256(str((defines, args, src, inc)).encode())
    for file in [*src, vlt]:
        digest.update(file.read_bytes())
    stamp = b / "sources.sha256"
    if stamp.exists() and stamp.read_text() == digest.hexdigest() and (b / TOP).exists():
        return
    stamp.unlink(missing_ok=True)
    print("Compiling", b / "build.log", flush=True)
    r.build(sources=src, includes=inc, defines=defines, hdl_toplevel=TOP, build_dir=b, always=True,
            build_args=args, log_file=str(b / "build.log"))
    stamp.write_text(digest.hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--waves", choices=(1, 2), type=int, default=1)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--build-only", action="store_true")
    parser.add_argument("--bad-weight", action="store_true",
                        help="require detection of one deliberately incorrect remote weight")
    args = parser.parse_args()
    r = get_runner("verilator")
    b = (Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "connected").resolve()
    build(r, b)
    if args.build_only:
        return

    from images import prepare
    waves, seed = args.waves, args.seed
    name = f"w{waves}_s{seed}" + ("_bad" if args.bad_weight else "")
    work = b / name
    work.mkdir(exist_ok=True)
    out = (Path(os.environ.get("RESULTS_DIR", ROOT / "results")) / "connected").resolve()
    out.mkdir(parents=True, exist_ok=True)
    fw = Path(os.environ.get("FW", b / "fw")).resolve()
    if not os.environ.get("FW"):
        subprocess.run([sys.executable, str(ROOT / "sw/ctl/build.py"), "--out", str(fw)], check=True)
    # ctl_mem reads its ROM at time zero. Bench.start loads it again with
    # the program under reset, as in the standalone controller test.
    (work / "rom.hex").write_bytes((fw / "rom.hex").read_bytes())
    sizes = prepare(work, waves, seed, args.bad_weight)
    env = dict(FW=str(fw), WORK=str(work), PARAMS="MINI=1", KIND="die", MINI_SEED=str(seed),
               WAVES=str(waves), SIZE0=str(sizes[0]), SIZE1=str(sizes[1]))
    plus = ["+verilator+rand+reset+2", f"+verilator+seed+{seed}", f"+seed={seed}", f"+work={work}",
            f"+mem={work}", f"+image={work}/image.txt", f"+size0={sizes[0]}", f"+size1={sizes[1]}",
            f"+rom={work}/rom.hex", f"+ram={work}/ram.hex", "+quiet=200"]
    log, xml = out / f"{name}.log", out / f"{name}.xml"
    xml.unlink(missing_ok=True)
    log.unlink(missing_ok=True)
    print("Running", log, flush=True)
    try:
        r.test(hdl_toplevel=TOP, hdl_toplevel_lang="verilog", test_module="test_connected", build_dir=b,
               test_dir=work, extra_env=env, plusargs=plus, seed=seed, results_xml=str(xml), log_file=str(log))
    except (RuntimeError, SystemExit):
        if not args.bad_weight:
            raise
    if args.bad_weight:
        failure = re.search(r"d0 c0 lane1 word=0*40 resp=0 last=0 got=([0-9a-f]+) want=([0-9a-f]+)", log.read_text())
        if not failure or int(failure[1], 16) ^ int(failure[2], 16) != 1:
            sys.exit(f"did not detect the injected byte at the right address, see {log}")
        print("Detected the injected bit on stack 2, die 0, channel 0, lane 1, word 64")
        return
    if get_results(xml) != (1, 0) or " paths=8 steps=2 layers=3 PASS" not in log.read_text():
        sys.exit(f"package failed, see {log}")
    for line in log.read_text().splitlines():
        if " PASS" in line:
            print(line)


if __name__ == "__main__":
    main()
