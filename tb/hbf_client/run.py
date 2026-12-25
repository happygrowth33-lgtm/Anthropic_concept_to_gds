#!/usr/bin/env python3
"""Build and run the real weight reader of the NPU in front of a real HBF channel, with Verilator + cocotb.

  python tb/hbf_client/run.py experts MODEL=m4 TR=2000 ATT=0,0.235 STAGE=0,1     experts layer after layer
                                      one simulation for every combination -> results/hbf_m4_channel.json
      MODEL    m4, v41f: MiniMax M4, DeepSeek-V4.1-Flash at full size; small: short experts, for function
      TR       array read time in ns           ATT    time between two layers, as a share of the stream time of a layer
      STAGE    1: weights may wait in HBM      LAYERS, EXPERTS, KINDS (different experts in flash), TOK, RING, HRATE
      RBER     raw bit errors per cell, for example 7.5e-5                SHIFT  pages per 1000 whose read level has moved
      MIN_GBS  fail below this rate            ROWS, HA_W, BANK_LG, ... parameters of tb_client.sv
  python tb/hbf_client/run.py stale   results that were made from other files than those of today

  HBF=read|chan|model   what stands behind the AXI ports: the read path alone (default), the complete channel, the behavioural model
  NPU=slice|lanes       the slice with its two FP4 tiles (default), or only the four lanes and a sink that compares every beat
  NPU_ROOT=<folder>     where m4_slice and its parts, m4.py, hbm_model.sv, hbf_ch_model.sv come from, if not from the repository
  OVER=<folder>         design files that are there (<folder>/hbf/x.sv) win over those of rtl/
  WR=easy               the simple write path tb/hbf_top/wr_easy.sv in place of hbf_wr_core
  KEEP=1                use the simulator that is there if its sources are the same; BUILD_ONLY=1 build it and stop
  SEED=<number>  PLUS=<plusargs>  NOTE=<text for the result row>
"""
import fcntl
import hashlib
import itertools
import json
import os
import sys
import time
from pathlib import Path
from xml.etree import ElementTree

from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
E = os.environ.get
NPU_ROOT, OVER = Path(E("NPU_ROOT") or ROOT), Path(E("OVER") or ROOT / "rtl")
SIDE, NPU = E("HBF", "read"), E("NPU", "slice")
TOP = "tb_client"
TESTS = {"experts": "test_experts", "day": "test_day"}
ROWS_OF = {"experts": ROOT / "results/hbf_m4_channel.json", "day": ROOT / "results/hbf_client_day.json"}
PARAMS = ("ROWS", "BANK_LG", "SLOT_LG", "MEM_LG", "HA_W", "BLK_LG", "LB_W", "SPARES", "STAGES", "HM_LG")
LISTS = ("TR", "ATT", "STAGE", "RBER", "SHIFT", "RING", "CASE")
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]
ONCE = ["bch_dec", "bch_enc", "hbf_rd_port", "hbf_rd_dir", "hbf_rd_plane", "hbf_rd_fill", "hbf_scr", "hbf_rd_lane"]   # translated once each
READ = ["hbf_pkg", "hbf_rr", "hbf_fifo", "hbf_ram_bw", "hbf_scr", "hbf_ecc_dec", "hbf_rd_port", "hbf_rd_xbar", "hbf_rd_plane", "hbf_rd_dir",
        "hbf_rd_sense", "hbf_rd_fill", "hbf_rd_core"]
PKG = ["hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg", "hbf_boot_pkg", "hbf_wr_pkg"]
PART = ["hbf_fifo", "hbf_rr", "hbf_ram_bw", "hbf_scr", "hbf_ecc_dec", "hbf_rd_*", "hbf_wr_*", "hbf_blk*", "hbf_cmd", "hbf_csr*", "hbf_route*",
        "hbf_log", "hbf_boot*", "hbf_therm", "hbf_pins", "hbf_channel"]


def hbf(name):
    return OVER / f"hbf/{name}.sv" if (OVER / f"hbf/{name}.sv").exists() else ROOT / f"rtl/hbf/{name}.sv"


def sources():
    npu = [NPU_ROOT / f"rtl/{f}.sv" for f in (["pe_row_fp4", "mac_tile_fp4", "weight_stage", "m4_slice"] if NPU == "slice" else [])]
    npu += [ROOT / "rtl/hbf_rd_lane.sv"] + ([NPU_ROOT / "tb/hbm_model.sv"] if NPU == "slice" else [])
    bench = [HERE / f"{f}.sv" for f in ("npu_hbf_join", "npu_copy", "mon_pages", "hbf_side", TOP)]
    ecc = [ROOT / f"rtl/hbf_ecc/{f}.sv" for f in ("bch_code_pkg", "bch_dec")]
    # the NPU before the models of the core dies: their last `unroll_disable` also hits the next loop of another file
    if SIDE == "model":
        return [ROOT / "rtl/ram_1r1w.sv"] + npu + [NPU_ROOT / "tb/hbf_ch_model.sv"] + bench
    if SIDE == "read":
        return [ROOT / "rtl/ram_1r1w.sv"] + npu + ecc + [hbf(f) for f in READ] + bench[:3] + [ROOT / "tb/hbf/nand_model.sv"] + bench[3:]
    names = [p for p in PKG if hbf(p).exists()]
    for part in PART:
        found = {f.stem for f in (ROOT / "rtl/hbf").glob(part + ".sv")} | {f.stem for f in (OVER / "hbf").glob(part + ".sv")}
        names += [n for n in sorted(found) if n not in names]
    easy = E("WR") == "easy"
    names = [n for n in names if not (easy and n.startswith("hbf_wr_"))]
    return [ROOT / "tb/hbf_top/ram_1r1w.sv"] + npu + ecc + [ROOT / "rtl/hbf_ecc/bch_enc.sv"] + [hbf(n) for n in names] + \
        ([ROOT / "tb/hbf_top/wr_easy.sv"] if easy else []) + bench[:3] + [ROOT / "tb/hbf_boot/nand_full.sv"] + bench[3:]


def digest(files):
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:8]


def scripts(kind):
    return [HERE / f"{f}.py" for f in (TESTS[kind], "npu", "host") if (HERE / f"{f}.py").exists()] + [NPU_ROOT / "tb/m4.py"]


def command(kind, args):
    env = [f"{k}={E(k)}" for k in ("HBF", "NPU", "WR", "SEED", "PLUS") if E(k)]
    return " ".join(env + ["python tb/hbf_client/run.py", kind] + [f"{k}={v}" for k, v in args.items()])


def keep(path, rows):
    """Rows replace the rows of the same command, one row per line."""
    with open(path, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        old = [r for r in json.loads(f.read() or "[]") if r["command"] not in {n["command"] for n in rows}]
        f.truncate(0)
        f.write("[\n" + ",\n".join(" " + json.dumps(r) for r in sorted(old + rows, key=lambda r: r["command"])) + "\n]\n")


def stale():
    for path in {*ROWS_OF.values()}:
        for r in json.loads(path.read_text()) if path.exists() else []:
            print(r["sources"], r["command"])


def build(kind, params):
    tag = "_".join([SIDE, NPU] + [f"{k}{v}" for k, v in params.items()] + [E("WR", "")]).rstrip("_")
    out = Path(E("BUILD_ROOT", ROOT / "build/hbf_client")) / tag
    out.mkdir(parents=True, exist_ok=True)
    lock = open(out / "lock", "w")              # a second run in the same folder waits, they share the log files
    fcntl.flock(lock, fcntl.LOCK_EX)
    r = get_runner("verilator")
    vlt = out / "public.vlt"                    # only the bench itself is visible to Python
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{TOP}" -var "*"\n' + "".join(f'no_inline -module "{m}"\n' for m in ONCE))
    commands, jobs = r._build_command, E("JOBS")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                                 for i, a in enumerate(c)] for c in commands()]
    src = sources()
    hdl, stamp = digest(src), out / "sources"
    if not (E("KEEP") and stamp.exists() and stamp.read_text() == hdl):
        stamp.unlink(missing_ok=True)
        t = time.time()
        # registers without reset start with random contents, as on silicon
        r.build(sources=src, hdl_toplevel=TOP, build_dir=out, parameters={k: int(v) for k, v in params.items()},
                defines={f"SIDE_{SIDE.upper()}": 1, **({"NPU_LANES": 1} if NPU == "lanes" else {})},
                build_args=WARN + ["--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique", "-CFLAGS", E("SIM_OPT", "-O2")], always=True)
        stamp.write_text(hdl)
        print(f"built in {time.time() - t:.0f} s")
    return r, out, lock


def main():
    kind, args = sys.argv[1], dict(a.split("=", 1) for a in sys.argv[2:])
    if kind == "stale":
        return stale()
    params = {k: args[k] for k in PARAMS if k in args}
    r, out, _lock = build(kind, params)
    if E("BUILD_ONLY"):
        return
    case = {k: v for k, v in args.items() if k not in PARAMS}
    os.environ["MODEL"] = case.get("MODEL", "m4")
    sys.path[1:1] = [str(HERE), str(NPU_ROOT / "tb")]
    import m4
    mem = out / f"{m4.MODEL}.hex"
    if not mem.exists():
        m4.write_mem(mem)
    # one simulation for every combination
    lists = {k: case[k].split(",") for k in LISTS if k in case}
    bad, seed = 0, E("SEED", "1")
    for values in itertools.product(*lists.values()):
        one = {**case, **dict(zip(lists, values))}
        cmd = command(kind, {**{k: v for k, v in one.items()}, **params})
        row, xml = out / "row.json", out / "result.xml"
        row.unlink(missing_ok=True)
        xml.unlink(missing_ok=True)
        t = time.time()
        r.test(hdl_toplevel=TOP, hdl_toplevel_lang="verilog", test_module=TESTS[kind], build_dir=out, seed=seed, results_xml=str(xml),
               extra_env={"CASE": json.dumps(one), "WORK": str(out), "SIDE": SIDE, "NPU": NPU, "MODEL": m4.MODEL,
                          "PARAMS": json.dumps({k: int(v) for k, v in params.items()})},
               plusargs=[f"+mem={mem}", f"+hm={mem}", f"+y={out}/y.hex", f"+trace={out}/trace.log", f"+pages={out}/pages.log", f"+hostlog={out}/host.log",
                         "+verilator+rand+reset+2", f"+verilator+seed+{seed}", *E("PLUS", "").split()])
        failed = not xml.exists() or any(c.find("failure") is not None or c.find("error") is not None for c in ElementTree.parse(xml).iter("testcase"))
        bad += failed
        rows = json.loads(row.read_text()) if row.exists() else []
        for x in rows if isinstance(rows, list) else [rows]:
            x |= {"passed": not failed, "command": cmd, "sources": digest(sources() + scripts(kind)), "seconds": round(time.time() - t)}
            if E("NOTE"):
                x["note"] = E("NOTE")
        if rows and not E("PLUS"):
            keep(ROWS_OF[kind], rows if isinstance(rows, list) else [rows])
        print("FAILED" if failed else "passed", f"{time.time() - t:.0f} s", cmd)
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
