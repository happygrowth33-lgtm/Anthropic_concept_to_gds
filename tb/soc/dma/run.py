#!/usr/bin/env python3
"""Build the bench of the channel's DMA and run its tests.

  python tb/soc/dma/run.py copies PL_LG=5 BLK_LG=3    random commands beside a stream of weights against the reference, SEEDS=1,2,3
  python tb/soc/dma/run.py copies -DDMA_BEH           the same with a description of the DMA instead of the circuit: checks the bench
  ... windows | limits | shares | resets | lost | long | order | rewrite    erases in short windows; how much may be under way; a share that changes; resets; many lost pages; the longest
                                                      counts; a step of weights that waits for a copy; blocks written again while the weights are read out of them
  ... port PL_LG=5 BLK_LG=3                           all weights go through the ring in HBM while its port stops now and then
  ... way PL_LG=5 BLK_LG=3                            how long a page of a window is on its way at worst, and what that costs the tiles: the reserve in cfg_t_prog
  ... reserve PL_LG=5 BLK_LG=3                        `rewrite` in windows with the reserve of the controller, for ports of HBM that let a read wait for FAIR=1,128,256,400 cycles
  ... lock PL_LG=5 BLK_LG=3                           the strip with an idle DMA beside the strip of before, cycle by cycle
  ... startup -DLINK PL_LG=5 BLK_LG=4                first clock through release of all channel resets, with randomized initial registers
  ... join PL_LG=5 BLK_LG=4                           with the real channel of the base die and the model of its core dies
  ... rates PL_LG=7 BLK_LG=10                         GB/s at the size of the product; ONLY="read write beside window moment", RATES=<file>
  ... copies -DLINK, join -DLINK                      with both ends of the link between the dies in between (dma_link.sv)
SEEDS=1,2,3; REUSE=1: the last build again; KEEP=1: files of good runs stay; SIM_OPT=-O0: builds faster, runs slower; BUILD_ROOT, WORK: folders; JOBS;
PLUS="progress=20000": more arguments of tb_dma.sv
Files: ref_dma.py (what the commands mean), traffic.py (random work), dma_flash.sv and dma_hbm.sv (the two memories), tb_dma.sv (bench), mutate.py (planted
faults), old.py (circuits of before), engine.py (the DMA beside the bench of the whole engine), dma_base.sv (the real base die), dma_link.sv (the link); by themselves: port.py with tb_port.sv (chan_mem alone,
with its own planted faults), reply.py with tb_reply.sv (chan_port alone: lost pages right before a reply), rounds.py (rates over many rounds), same.py (proof that the strip without a command is the old one)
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
sys.path.insert(1, str(HERE.parent))
from package_sources import package_sources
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


def link_ends():
    """The files of the link between the dies: npu_flash_end, adapters, hbf_link_dev, the model of the PHYs, as tb/npu puts them together."""
    aou, hbf = ROOT / "third_party/tt-oca-harness-aou/RTL", ["pkg", "mgt_pkg", "csr_pkg", "sbreg_pkg", "sync", "sync_iso", "sync_req", "sync_bus", "sbreg_mux", "sbreg_host", "base_die_fdi"]
    parts = ("AOU_FDI_BRINGUP_CTRL", "AOU_TX_FDI_IF", "AOU_ACTIVATION_CTRL", "AOU_CORE_SFR", "AOU_SYNC_FIFO_NS1M")
    return ([ROOT / "tb/link/lint.vlt", aou / "packet_def_pkg.sv"] + sorted(p for p in aou.rglob("*.*v") if p.stem in parts) + [ROOT / f"rtl/hbf/hbf_{n}.sv" for n in hbf]
            + [p for p in sorted((ROOT / "rtl/link").glob("hbf_*.sv")) if p.stem not in ("hbf_link_host", "hbf_link_core")] + sorted((ROOT / "rtl/link").glob("npu_*.sv"))
            + [ROOT / f"rtl/ucie/ucie_adapter{n}.sv" for n in ("_pkg", "_tx", "_rx", "_sb", "_lsm", "", "_wrap")] + [ROOT / "tb/npu/phy_model.sv", HERE / "dma_link.sv"])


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
    src = [ROOT / "rtl/engine/eng_pkg.sv", ROOT / "rtl/link/npu_host_wr.sv"] if "DMA_BEH" in defines else package_sources(sources(), out)
    if {"OLD_STRIP", "LOCK"} & set(defines):
        src += old.old_sources(ROOT, out / "old", BEFORE, ["npu_rd_core", "npu_strip"])
    src += [HERE / f"{b}.sv" for b in bench if b != "dma_beh" or "DMA_BEH" in defines]
    if "REAL_BASE" in defines:
        src = src[:1] + base_die() + src[1:-1] + [HERE / "dma_base.sv", src[-1]]
        if not os.environ.get("REAL_ECC"):
            change = {"bch_dec.sv": HERE / "dma_ecc.sv"} | (change or {})      # half of the program, see there
    if "LINK" in defines:
        src = src[:1] + link_ends() + src[1:]
    src = list(dict.fromkeys(src))                              # packages of the base die stand in both lists
    if "FAULTS" in defines:
        (out / "dma_fault.sv").write_text("package dma_fault;\n    int f;\nendpackage\n")
        src = [out / "dma_fault.sv", *src]
    src = [Path((change or {}).get(f.name, f)) for f in src if f.name != "ram_1r1w.sv"] + [ROOT / "tb/hbf_top/ram_1r1w.sv" if "REAL_BASE" in defines else HERE / "dma_ram.sv"]
    defines = [*defines, *(["SIDE_CHAN"] if "REAL_BASE" in defines else []), *(["ASSERTION_ON"] if "LINK" in defines else [])]
    once = out / "once.vlt"
    once.write_text("`verilator_config\n" + "".join(f'no_inline -module "{m}"\n' for m in ([] if "DMA_BEH" in defines else ONCE) + (ONCE_BASE if "REAL_BASE" in defines else []) + (["ucie_adapter_wrap"] if "LINK" in defines else [])))
    cmd = ["verilator", "--binary", "--timing", "--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique", "-j", os.environ.get("JOBS", "1"), "-CFLAGS", "-std=c++20 -fcoroutines", "-MAKEFLAGS", f"OPT_FAST={os.environ.get('SIM_OPT', '-O1')} OPT_SLOW=-O0 OPT_GLOBAL=-O1",
           "--top-module", top, "--Mdir", str(out), "-o", "sim", *WARN, *(["-Wno-UNUSEDLOOP"] if {"REAL_BASE", "LINK"} & set(defines) else []), *(["-Wno-SYNCASYNCNET", "--timescale", "1ns/1ps"] if "LINK" in defines else []), *(["--output-groups", "12"] if {"REAL_BASE", "LINK"} & set(defines) else []),
           *(f"-G{k}={v}" for k, v in params.items()), *(f"-D{d}" for d in defines), str(once), *map(str, src)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    (out / "build.log").write_text(" ".join(cmd) + "\n" + r.stdout + r.stderr)
    if r.returncode:
        sys.exit(f"build failed, see {out}/build.log\n" + "\n".join((r.stdout + r.stderr).splitlines()[:40]))
    for f in out.glob("*"):                                     # 100 MB that nobody needs any more
        if f.is_file() and f.name not in ("sim", "build.log"):
            f.unlink()
    return out / "sim"


def simulate(sim, work, **plus):
    """-> text of the run; the files are in work."""
    log = Path(work) / "sim.log"
    more = [f"+{x}" for x in os.environ.get("PLUS", "").split()]
    with open(log, "w") as f:
        code = subprocess.run([str(sim), f"+work={work}", f"+verilator+seed+{plus.get('seed', 1)}", "+verilator+rand+reset+2", *(f"+{k}={v}" for k, v in plus.items()), *more], stdout=f, stderr=subprocess.STDOUT, cwd=work).returncode
    return code, log.read_text()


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
