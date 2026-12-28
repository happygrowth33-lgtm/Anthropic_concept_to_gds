"""Build and run a two-die package with co-simulated RTL arithmetic."""
import argparse
import fcntl
import hashlib
import importlib.util
import os
from pathlib import Path
import subprocess
import sys

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TOP = "tb_distributed"


def runner(name, path):
    sys.path.insert(1, str(path))
    spec = importlib.util.spec_from_file_location(name, path / "run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build(r, b, clocked=False, focused=False, real_phy=False):
    ctl = runner("ctl_build", HERE.parent / "ctl")
    eng = runner("eng_build", HERE.parent / "eng")
    hbf = runner("hbf_build", ROOT / "tb/hbf_die")
    b.mkdir(parents=True, exist_ok=True)
    files, inc = ctl.files("die")
    connected = HERE.parent / "connected"
    hbm = ROOT / "tb/hbm"
    hrtl = ROOT / "rtl/hbm"
    ucie = ROOT / "tb/ucie/adapter"
    phy = runner("adapter_build", ucie).REAL if real_phy else [ucie / "rdi_model.sv"]
    src = list(dict.fromkeys([connected / "connected_pkg.sv", *files, *eng.sources("engine", b),
                              *hbf.sources("package"), *sorted((ROOT / "rtl/soc").glob("chan_*.sv")),
                              *sorted((ROOT / "rtl/soc").glob("bridge*.sv")), HERE.parent / "dma/dma_dut.sv",
                              hrtl / "hbm_pkg.sv", *sorted(hrtl.glob("*.sv")),
                              *(hbm / f"hbm4_{part}.sv" for part in ("pkg", "cfg_pkg", "pc", "phy", "slice")),
                              *phy, ucie / "d2d_adapter.sv", HERE / "peer.sv",
                              connected / "tb_connected.sv", HERE / "store.sv", HERE / "stack.sv", HERE / f"{TOP}.sv"]))
    src = [f for f in src if f.name not in ("hbm_model.sv", "hbf_ch_model.sv")]
    if clocked:
        attn = ROOT / "rtl/attn"
        src += [attn / "attn_pkg.sv", *sorted(f for f in attn.glob("*.sv") if f.name != "attn_pkg.sv"),
                HERE / "route6.sv", HERE / "compute_slice.sv", HERE / "job_hub.sv"]
    if focused:
        src.append(HERE / "tb_compute.sv")
    inc += [hbf.AOU / "AXI4MUX_3X1", hbf.AOU / "LIB/ASYNC_APB_BRIDGE"]
    vlt = b / "connected.vlt"
    shared = """tb_ctl tb_eng npu_flash_end npu_strip npu_rd_lane npu_act_seg npu_edge_a npu_mid_core
                npu_edge_b npu_hbm_end eng_fadd vec_fix2f swiglu_lane mac_tile_fp4_core pe_row_fp4
                ucie_adapter_wrap bch_dec bch_enc hbf_rd_port hbf_rd_dir hbf_rd_plane
                hbf_scr npu_host eng_channel dma_dut hbm4_slice hbm4_pc hbm_ctrl_ram nand_full core_dies tb_die phy_model mesh_node net_model"""
    public = {"tb_ctl": "*", TOP: "opened pages beats returns", "net_model": "post count complete inbox"}
    if clocked:
        shared += " compute_slice attn_tile norm_rope_unit router_top4"
        public["job_hub"] = "inbuf outbuf post complete remote jobs0 jobs1 hreads0 hreads1 wide_in wide_out"
    vlt.write_text("`verilator_config\n"
                   + "".join(f'hier_block -module "{m}"\n' for m in (() if focused else ("npu_end", "hbf_base_die_ch")))
                   + "".join(f'no_inline -module "{m}"\n' for m in shared.split())
                   + "".join(f'public_flat_rw -module "{m}" -var "{v}"\n'
                             for m, vs in public.items() for v in vs.split()))
    commands = r._build_command
    opt = os.environ.get("SIM_OPT", "-O1")
    def build_commands():
        cmds = [[str(vlt) if a == "--public-flat-rw" else os.environ.get("JOBS", "2")
                 if c[i-1] == "-j" else a for i, a in enumerate(c)] for c in commands()]
        if not focused:
            cmds[1:1] = [[*cmds[1][:cmds[1].index("-f") + 1], "Vtop_hier.mk",
                      "CFG_CXXFLAGS_COROUTINES=-fcoroutines", t] for t in ("Vtop.mk", "hier_build")]
        return [c + ([f"OPT_FAST={opt}", "OPT_SLOW=-O0"] if c[0] == "make" else []) for c in cmds]
    r._build_command = build_commands
    defines = dict.fromkeys("RVFI DIE_MESH TILE HBF_STACK HBF_CDC_RANDOM ASSERTION_ON ENGINE_REAL CONNECTED DISTRIBUTED".split(), 1)
    args = ctl.WARN + ctl.QUIET + ["--timescale", "1ns/1ps", "--timing", "--no-sched-zero-delay",
           "--hierarchical", "-Wno-HIERBLOCK", "-Wno-HIERPARAM", "--assert", "-O3", "--unroll-count", "48", "--x-assign", "unique", "--x-initial", "unique",
           "--output-split", "20000", "-CFLAGS", "-std=gnu++20 -fcoroutines",
           "-MAKEFLAGS", f"OPT_FAST={opt} OPT_SLOW=-O0 OPT_GLOBAL=-O1"]
    if clocked:
        defines["PACKAGE_CLOCKED"] = 1
    if focused:
        args.remove("--hierarchical")
    top = "tb_compute" if focused else TOP
    digest = hashlib.sha256(str((defines, args, src, inc)).encode())
    for file in [*src, vlt]:
        digest.update(file.read_bytes())
    stamp = b / "sources.sha256"
    if stamp.exists() and stamp.read_text() == digest.hexdigest() and (b / top).exists():
        return
    stamp.unlink(missing_ok=True)
    print("Compiling", b / "build.log", flush=True)
    r.build(sources=src, includes=inc, defines=defines, hdl_toplevel=top, build_dir=b, always=True,
            build_args=args, log_file=str(b / "build.log"))
    stamp.write_text(digest.hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--waves", choices=(1, 2), type=int, default=1)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--build-only", action="store_true")
    parser.add_argument("--mesh-startup", action="store_true",
                        help="test both controller return paths immediately after reset, then stop")
    parser.add_argument("--phy", choices=("model", "real"), default=os.environ.get("PHY", "model"),
                        help="use real for the compute bridge RTL logical PHY and modeled lanes")
    parser.add_argument("--integrated", action="store_true", help="clock arithmetic inside the package and run the remote CPU")
    parser.add_argument("--compute-only", action="store_true", help="check the clocked arithmetic and wide link without flash or CPUs")
    parser.add_argument("--bad-result", action="store_true",
                        help="with --compute-only, require detection of a bit flip after remote arithmetic")
    parser.add_argument("--model", choices=("demo_a", "demo_b"), default="demo_a")
    args = parser.parse_args()
    r = get_runner("verilator")
    if args.compute_only and (args.mesh_startup or args.integrated):
        parser.error("--compute-only is a standalone check")
    if args.bad_result and not args.compute_only:
        parser.error("--bad-result requires --compute-only")
    kind = "compute" if args.compute_only else "integrated" if args.integrated else "distributed"
    if args.phy not in ("model", "real"):
        parser.error("set PHY to model or real")
    if args.phy == "real":
        kind += "_phy"
    top = "tb_compute" if args.compute_only else TOP
    b = (Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / kind).resolve()
    # Parallel model runs share the executable, ROM and patched source tree.
    # Regenerating those sources removes the previous build's private copies.
    b.mkdir(parents=True, exist_ok=True)
    with (b / ".build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        build(r, b, args.integrated or args.compute_only, args.compute_only, args.phy == "real")
        if not (args.compute_only or args.integrated or args.mesh_startup):
            subprocess.run(["bash", str(HERE / "build_kernels.sh")], check=True, env={**os.environ, "BUILD_ROOT": str(b.parent)})
        if args.build_only:
            return

        fw = Path(os.environ.get("FW", b / "fw")).resolve()
        if not os.environ.get("FW"):
            subprocess.run([sys.executable, str(ROOT / "sw/ctl/build.py"), "--out", str(fw)], check=True)

    from layout import prepare
    waves, seed = args.waves, args.seed
    name = f"{args.model}_w{waves}_s{seed}"
    if args.mesh_startup:
        name = f"mesh_startup_{name}"
    if args.bad_result:
        name = f"bad_result_{name}"
    work = b / name
    work.mkdir(exist_ok=True)
    out = (Path(os.environ.get("RESULTS_DIR", ROOT / "results")) / kind).resolve()
    out.mkdir(parents=True, exist_ok=True)
    (work / "rom.hex").write_bytes((fw / "rom.hex").read_bytes())
    size = 0 if args.compute_only else prepare(work, args.model, waves, seed)
    sys.path.insert(1, str(HERE.parent / "connected"))
    env = dict(KERNEL_BUILD=str(b.parent), FW=str(fw), WORK=str(work), PARAMS="MINI=1", KIND="die", MINI_SEED=str(seed),
               WAVES=str(waves), PACKAGE_MODEL=args.model, PAGES=str(size))
    plus = ["+verilator+rand+reset+2", f"+verilator+seed+{seed}", f"+seed={seed}", f"+work={work}",
            f"+size0={size}", f"+size1={size}", f"+rom={work}/rom.hex", f"+ram={work}/ram.hex", "+quiet=500"]
    log, xml = out / f"{name}.log", out / f"{name}.xml"
    xml.unlink(missing_ok=True)
    log.unlink(missing_ok=True)
    print("Running", log, flush=True)
    module = "test_mesh_startup" if args.mesh_startup else "test_distributed"
    if args.compute_only:
        module = "test_compute"
    env["INTEGRATED"] = "1" if args.integrated else "0"
    env["BRIDGE_PHY"] = args.phy
    env["BAD_RESULT"] = "1" if args.bad_result else "0"
    r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=module, build_dir=b,
           test_dir=work, extra_env=env, plusargs=plus, seed=seed, results_xml=str(xml), log_file=str(log))
    marker = (f"MESH_STARTUP seed={seed} controllers=2 replies=4 PASS" if args.mesh_startup else
              f"DISTRIBUTED model={args.model} seed={seed} waves={waves} channels=64 steps=2 layers=3 PASS")
    if args.compute_only:
        check = "BAD_RESULT_REJECTED" if args.bad_result else "COMPUTE"
        marker = f"{check} model={args.model} seed={seed} waves={waves} PASS"
    if args.integrated and not args.mesh_startup:
        marker = f"INTEGRATED model={args.model} seed={seed} waves={waves} channels=64 steps=2 layers=3 PASS"
    if get_results(xml) != (1, 0) or marker not in log.read_text():
        sys.exit(f"package failed, see {log}")
    for line in log.read_text().splitlines():
        if " PASS" in line:
            print(line)


if __name__ == "__main__":
    main()
