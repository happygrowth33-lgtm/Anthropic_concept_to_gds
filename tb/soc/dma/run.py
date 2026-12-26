#!/usr/bin/env python3
"""Build the bench of the channel's DMA and run its tests.

  python tb/soc/dma/run.py copies PL_LG=5             random commands against the reference, SEEDS=1,2,3
  python tb/soc/dma/run.py copies -DDMA_BEH           the same with a description of the DMA instead of the circuit: checks the bench
Files: ref_dma.py (what the commands mean), dma_flash.sv and dma_hbm.sv (the two memories), tb_dma.sv (bench)
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import old

BEFORE = "a5ead2c"                                      # the last commit without a DMA
ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "-Wno-PROCASSINIT"]


SLOW = ("pe_row_fp4.sv", "mac_tile_fp4.sv", "swiglu_q4.sv")     # the arithmetic of the tiles; tb/engine/fast_models.sv takes the same time without it


def sources(fast=True):
    pkg = ROOT / "rtl/engine/eng_pkg.sv"
    rtl = [pkg] + [f for d in ("engine", "vec", ".", "npu") for f in sorted((ROOT / "rtl" / d).glob("*.sv")) if f != pkg and not (fast and f.name in SLOW)]
    return rtl + ([ROOT / "tb/engine/fast_models.sv"] if fast else []) + sorted((ROOT / "rtl/soc").glob("chan_*.sv")) + [ROOT / "rtl/link/npu_host_wr.sv"]


def base_die():
    """The files of a complete channel of the base die and of its core dies, as tb/hbf_client puts them together."""
    spec = importlib.util.spec_from_file_location("client_run", ROOT / "tb/hbf_client/run.py")
    client = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(client)
    mine = {"npu_hbf_join.sv", "npu_copy.sv", "mon_pages.sv", "tb_client.sv", "hbf_rd_lane.sv", "hbf_rd_lane_ctl.sv", "hbf_rd_lane_dp.sv", "npu_ramfifo.sv", "ram_1r1w.sv"}
    return [f for f in client.sources("chan", "lanes") if f.name not in mine]


# translated once, however often they stand in the design
ONCE = ["npu_rd_lane", "npu_act_seg", "eng_fadd", "vec_fix2f", "swiglu_lane", "npu_host_wr"]
ONCE_BASE = ["bch_dec", "bch_enc", "hbf_rd_port", "hbf_rd_dir", "hbf_rd_plane", "hbf_rd_fill", "hbf_scr"]


def build(params, defines=(), bench=("dma_tb_pkg", "dma_hbm", "dma_flash", "dma_beh", "dma_dut", "tb_dma"), top="tb_dma", change=None, folder=None):
    """-> the program. change: {file name: other file}, for planted faults."""
    tag = "_".join([top] + [f"{k}{v}" for k, v in params.items()] + [d.replace("=", "") for d in defines])
    out = Path(folder or os.environ.get("BUILD_ROOT", ROOT / "build/soc_dma")) / tag
    if os.environ.get("REUSE") and (out / "sim").exists():
        return out / "sim"                                      # the last build of this configuration again
    out.mkdir(parents=True, exist_ok=True)
    src = [ROOT / "rtl/engine/eng_pkg.sv", ROOT / "rtl/link/npu_host_wr.sv"] if "DMA_BEH" in defines else sources()
    if {"OLD_STRIP", "LOCK"} & set(defines):
        src += old.old_sources(ROOT, out / "old", BEFORE, ["npu_rd_core", "npu_strip"])
    src += [HERE / f"{b}.sv" for b in bench if b != "dma_beh" or "DMA_BEH" in defines]
    if "REAL_BASE" in defines:
        src = src[:1] + base_die() + src[1:-1] + [HERE / "dma_base.sv", src[-1]]
    src = [Path((change or {}).get(f.name, f)) for f in src if f.name != "ram_1r1w.sv"] + [ROOT / "tb/hbf_top/ram_1r1w.sv" if "REAL_BASE" in defines else HERE / "dma_ram.sv"]
    defines = [*defines, *(["SIDE_CHAN"] if "REAL_BASE" in defines else [])]
    once = out / "once.vlt"
    once.write_text("`verilator_config\n" + "".join(f'no_inline -module "{m}"\n' for m in ([] if "DMA_BEH" in defines else ONCE) + (ONCE_BASE if "REAL_BASE" in defines else [])))
    cmd = ["verilator", "--binary", "--timing", "--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique", "-j", os.environ.get("JOBS", "1"), "-CFLAGS", "-std=c++20 -fcoroutines", "-MAKEFLAGS", f"OPT_FAST={os.environ.get('SIM_OPT', '-O1')} OPT_SLOW=-O0 OPT_GLOBAL=-O1",
           "--top-module", top, "--Mdir", str(out), "-o", "sim", *WARN, *(f"-G{k}={v}" for k, v in params.items()), *(f"-D{d}" for d in defines), str(once), *map(str, src)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    (out / "build.log").write_text(" ".join(cmd) + "\n" + r.stdout + r.stderr)
    if r.returncode:
        sys.exit(f"build failed, see {out}/build.log\n" + "\n".join((r.stdout + r.stderr).splitlines()[:40]))
    return out / "sim"


def simulate(sim, work, **plus):
    """-> text of the run; the files are in work."""
    r = subprocess.run([str(sim), f"+work={work}", f"+verilator+seed+{plus.get('seed', 1)}", "+verilator+rand+reset+2", *(f"+{k}={v}" for k, v in plus.items())], capture_output=True, text=True, cwd=work)
    (Path(work) / "sim.log").write_text(r.stdout + r.stderr)
    return r.returncode, r.stdout + r.stderr


def main():
    import test_dma
    kind, *rest = sys.argv[1:]
    params = {k: int(v) for k, v in (a.split("=") for a in rest if not a.startswith("-D"))}
    defines = [a[2:] for a in rest if a.startswith("-D")]
    seeds = [int(s) for s in os.environ.get("SEEDS", "1,2,3,4,5").split(",")]
    wrong = getattr(test_dma, kind)(params, defines, seeds)
    print(f"{kind}: {wrong} wrong")
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
