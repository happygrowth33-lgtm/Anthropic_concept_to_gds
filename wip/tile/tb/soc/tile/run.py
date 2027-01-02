#!/usr/bin/env python3
"""Build and run the bench of the attention tile (tile_ctl, tile_out, the real attn_tile) with Verilator and cocotb.

  python tb/soc/tile/run.py chip16 SEEDS=1-6             records of all kinds, 16 rows, tokens on two dies and in two halves
  python tb/soc/tile/run.py demo WHAT=mat,att SEEDS=1,5  8 rows, the small die; WHAT = first, mat, att, mixed, regs, agree, meet, slices, rate_mat, rate_att, m4, v41
  python tb/soc/tile/run.py chip16 HOW=slow              one manner of the memory: calm, mixed, hold, turn, stops, slow, order (cases.HOW)
  python tb/soc/tile/run.py chip NR=16 WHAT=m4           product size: 128 rows
Names with small letters are shapes (tile_ref.SHAPES), NR and SLOT_LG are parameters of the RTL, everything else goes into the environment of the test.
BUILD_ROOT: where to build. SIM: folder with a finished tb_tile, nothing is built. RTL: folder with other versions of files of rtl/ (for mutate.py). PLUS: more plusargs. JOBS: processes of the compiler."""
import os
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "-Wno-UNOPTFLAT"]


def parameters(name):
    import tile_ref as T
    z = T.SHAPES[name]
    ty, py = z.tile_y, z.port_y
    lg = lambda n: n.bit_length() - 1
    return dict(DIE_LG=z.die, VT_LG=z.vt, HALF_LG=z.half, COL_LG=lg(z.cols), ROW_LG=lg(len(ty[0])), TILE_Y0=ty[0][0], TILE_Y1=ty[-1][0], PORT_LG=z.port_lg, NEAR0=py[0][0], FAR0=py[0][-1], NEAR1=py[-1][0], FAR1=py[-1][-1],
                CTL_Y=z.ctl[1], REQ_LG=lg(z.reqs))


def main():
    shape = sys.argv[1]
    args = dict(a.split("=", 1) for a in sys.argv[2:])
    params = parameters(shape)
    params.update({k: int(args.pop(k)) for k in ("NR", "SLOT_LG") if k in args})
    tag = f"tile_{shape}_nr{params.get('NR', 64)}"
    build = Path(os.environ["SIM"]).resolve() if "SIM" in os.environ else Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / tag
    build.mkdir(parents=True, exist_ok=True)
    r = get_runner("verilator")
    # only the bench's own ports are public; a group of eight rows is compiled once (as in tb/attn/run.py)
    vlt = build / "public.vlt"
    vlt.write_text('`verilator_config\npublic_flat_rw -module "tb_tile" -var "*"\nhier_block -module "attn_group"\n')
    commands, jobs = r._build_command, os.environ.get("JOBS", "1")
    swap = {"--public-flat-rw": str(vlt), "Vtop.mk": "Vtop_hier.mk"}
    r._build_command = lambda: [[jobs if c[i - 1] == "-j" else swap.get(a, a) for i, a in enumerate(c)] for c in commands()]
    other = Path(os.environ["RTL"]) if "RTL" in os.environ else None
    pick = lambda f: other / f.name if other and (other / f.name).exists() else f
    attn, soc = ROOT / "rtl/attn", ROOT / "rtl/soc"
    src = [soc / "soc_rec_pkg.sv", soc / "mesh_pkg.sv", soc / "tile_pkg.sv", attn / "attn_pkg.sv"]
    src += sorted(set(attn.glob("*.sv")) - set(src)) + [ROOT / "rtl/ram_1r1w.sv"] + sorted(set(soc.glob("tile_*.sv")) - set(src))
    src += [ROOT / f for f in os.environ.get("MORE_RTL", "").split()] + [HERE / "tb_tile.sv"]
    if "SIM" in os.environ:                                             # a finished simulator, nothing is built
        r._sources = r._vhdl_sources = r._verilog_sources = []
    else:
        r.build(sources=[pick(f) for f in src], hdl_toplevel="tb_tile", build_dir=build, parameters=params,
                build_args=WARN + ["--hierarchical", "--assert", "--x-initial", "unique", "--x-assign", "unique", "-O3", "-CFLAGS", os.environ.get("SIM_OPT", "-O2")], always=True)
    if args.pop("BUILD", None) == "only":
        return
    env = {"PYTHONPATH": str(HERE), "SHAPE": shape, "PYTHONDONTWRITEBYTECODE": "1", **args}
    xml = build / f"results_{os.getpid()}.xml"
    r.hdl_toplevel, r.hdl_toplevel_lang = "tb_tile", "verilog"
    r.test(hdl_toplevel="tb_tile", hdl_toplevel_lang="verilog", test_module="test_tile", build_dir=build, extra_env=env, plusargs=["+verilator+rand+reset+2", "+verilator+seed+" + os.environ.get("SEED", "1"), *os.environ.get("PLUS", "").split()], testcase=args.get("TESTCASE"), results_xml=str(xml))
    bad = get_results(xml)[1]
    xml.unlink()
    sys.exit(1 if bad else 0)


main()
