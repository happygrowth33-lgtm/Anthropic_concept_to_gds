#!/usr/bin/env python3
"""Build and run the real weight reader of the NPU in front of a real HBF channel, with Verilator + cocotb.

  python tb/hbf_client/run.py experts MODEL=m4 TR=2000 ATT=0,0.235 STAGE=0,1     experts layer after layer
                                      one simulation for every combination -> results/hbf_m4_channel.json
      MODEL    m4, v41f: MiniMax M4, DeepSeek-V4.1-Flash at full size; small: short experts, for function
      TR       array read time in ns           ATT    time between two layers, as a share of the stream time of a layer
      STAGE    1: weights may wait in HBM      LAYERS, EXPERTS, KINDS (different experts in flash), TOK, RING, HRATE
      RBER     raw bit errors per cell, for example 7.5e-5                SHIFT  pages per 1000 whose read level has moved
      MIN_GBS  fail below this rate            ROWS, HA_W, BANK_LG, ... parameters of tb_client.sv
      EACH=ATT=0:LAYERS=1/ATT=0.235            several runs in one simulation, for the complete channel, which takes long to start
  python tb/hbf_client/run.py day CASE=...   the work of the firmware beside the experts, see test_day.py -> results/hbf_client_day.json
  python tb/hbf_client/run.py stale   results that were made from other files than those of today

  HBF=read|chan|model   what stands behind the AXI ports: the read path alone (default), the complete channel, the behavioural model
  NPU=slice|lanes       the slice with its two FP4 tiles (default), or only the four lanes and a sink that compares every beat
  NPU_ROOT=<folder>     where m4_slice and its parts, m4.py, hbm_model.sv, hbf_ch_model.sv come from, if not from the repository
  OVER=<folder>         design files that are there (<folder>/hbf/x.sv) win over those of rtl/
  KEEP=1                use the simulator that is there if its sources are the same; BUILD_ONLY=1 build it and stop
  NEW=1                 complete channel: begin with a new device and load the experts first, instead of the core dies of the day before
  SEED=<number>  PLUS=<plusargs>  NOTE=<text for the result row>  SIM_OPT=<flags of the C++ compiler, default -O2>
"""
import fcntl
import hashlib
import itertools
import json
import os
import shutil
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
FUNCTION = ("first", "life", "later", "mixed", "greedy", "crowded", "stages")       # cases that begin with a new device
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]
ONCE = ["bch_dec", "bch_enc", "hbf_rd_port", "hbf_rd_dir", "hbf_rd_plane", "hbf_rd_fill", "hbf_scr", "hbf_rd_lane_ctl"]   # translated once each
READ = ["hbf_pkg", "hbf_rr", "hbf_fifo", "hbf_ram_bw", "hbf_scr", "hbf_ecc_dec", "hbf_rd_port", "hbf_rd_xbar", "hbf_rd_plane", "hbf_rd_dir",
        "hbf_rd_sense", "hbf_rd_fill", "hbf_rd_core"]
PKG = ["hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg", "hbf_boot_pkg", "hbf_wr_pkg"]
PART = ["hbf_fifo", "hbf_rr", "hbf_way", "hbf_tap", "hbf_adm_rt", "hbf_mgt", "hbf_dat", "hbf_ram_bw", "hbf_scr", "hbf_ecc_dec", "hbf_rd_*", "hbf_wr_*", "hbf_blk*", "hbf_cmd", "hbf_csr*", "hbf_route*",
        "hbf_log", "hbf_boot*", "hbf_therm", "hbf_pins", "hbf_channel"]


def hbf(name):
    return OVER / f"hbf/{name}.sv" if (OVER / f"hbf/{name}.sv").exists() else ROOT / f"rtl/hbf/{name}.sv"


def sources(side=SIDE, npu=NPU):
    slice_ = npu == "slice"
    npu = [NPU_ROOT / f"rtl/{f}.sv" for f in (["pe_row_fp4", "pe_group_fp4", "mac_tile_fp4", "engine/eng_fifo", "weight_stage_ctl", "weight_stage", "m4_slice"] if slice_ else [])]
    npu += [ROOT / f"rtl/{f}.sv" for f in ("hbf_rd_lane", "hbf_rd_lane_ctl", "hbf_rd_lane_dp", "npu_ramfifo")] + ([NPU_ROOT / "tb/hbm_model.sv"] if slice_ else [])
    bench = [HERE / f"{f}.sv" for f in ("npu_hbf_join", "npu_copy", "mon_pages", "hbf_side", TOP)]
    ecc = [ROOT / f"rtl/hbf_ecc/{f}.sv" for f in ("bch_code_pkg", "bch_root", "bch_dec")]
    # the NPU before the models of the core dies: their last `unroll_disable` also hits the next loop of another file
    if side == "model":
        return [ROOT / "rtl/ram_1r1w.sv"] + npu + [NPU_ROOT / "tb/hbf_ch_model.sv"] + bench
    if side == "read":
        return [ROOT / "rtl/ram_1r1w.sv"] + npu + ecc + [hbf(f) for f in READ] + bench[:3] + [ROOT / "tb/hbf/nand_model.sv"] + bench[3:]
    names = [p for p in PKG if hbf(p).exists()]
    for part in PART:
        found = {f.stem for f in (ROOT / "rtl/hbf").glob(part + ".sv")} | {f.stem for f in (OVER / "hbf").glob(part + ".sv")}
        names += [n for n in sorted(found) if n not in names]
    return [ROOT / "tb/hbf_top/ram_1r1w.sv"] + npu + ecc + [ROOT / f"rtl/hbf_ecc/{f}.sv" for f in ("bch_dec_seq", "bch_enc")] + [hbf(n) for n in names] + \
        bench[:3] + [ROOT / "tb/hbf_boot/nand_full.sv"] + bench[3:]


def digest(files):
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:8]


def scripts(kind, side=SIDE):
    return [HERE / f"{f}.py" for f in [TESTS[kind], "npu"] + (["port", "host"] if side == "chan" else [])] + [NPU_ROOT / "tb/m4.py"]


def command(kind, args):
    env = [f"{k}={E(k)}" for k in ("HBF", "NPU", "SEED", "PLUS") if E(k)]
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
    """Rows that were not made from the files of today."""
    old = 0
    for kind, path in ROWS_OF.items():
        for r in json.loads(path.read_text()) if path.exists() else []:
            env = dict(w.split("=", 1) for w in r["command"].split(" python ")[0].split()) if not r["command"].startswith("python") else {}
            side = env.get("HBF", "read")
            now = digest(sources(side, env.get("NPU", "slice")) + scripts(kind, side))
            if r["sources"] != now:
                old += 1
                print(f"{path.name}: {r['command']}")
    print(f"{old} rows from other files")
    sys.exit(bool(old))


def build(kind, params):
    tag = "_".join([SIDE, NPU] + [f"{k}{v}" for k, v in params.items()])
    out = Path(E("BUILD_ROOT", ROOT / "build/hbf_client")) / tag
    out.mkdir(parents=True, exist_ok=True)
    lock = open(out / "lock", "w")              # a second run in the same folder waits, they share the log files
    fcntl.flock(lock, fcntl.LOCK_EX)
    r = get_runner("verilator")
    vlt = out / "public.vlt"                    # only the bench itself is visible to Python
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{TOP}" -var "*"\n' + "".join(f'no_inline -module "{m}"\n' for m in ONCE))
    commands, jobs = r._build_command, E("JOBS")
    opt = [f"OPT_FAST={E('SIM_OPT', '-O2')}", f"OPT_GLOBAL={E('SIM_OPT', '-O2')}", "OPT_SLOW=-O0"]      # slow: what runs once
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                                 for i, a in enumerate(c)] + (opt if Path(c[0]).name == "make" else []) for c in commands()]
    src = sources()
    hdl, stamp = digest(src), out / "sources"
    if not (E("KEEP") and stamp.exists() and stamp.read_text() == hdl):
        stamp.unlink(missing_ok=True)
        t = time.time()
        # registers without reset start with random contents, as on silicon
        r.build(sources=src, hdl_toplevel=TOP, build_dir=out, parameters={k: int(v) for k, v in params.items()},
                defines={f"SIDE_{SIDE.upper()}": 1, **({"NPU_LANES": 1} if NPU == "lanes" else {})},
                build_args=WARN + ["--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique"], always=True)
        stamp.write_text(hdl)
        print(f"built in {time.time() - t:.0f} s")
    return r, out, lock


def simulate(r, out, kind, case, params, mem, *plus):
    """One simulation. Returns whether it failed and the rows it made."""
    import m4
    row, xml = out / "row.json", out / "result.xml"
    row.unlink(missing_ok=True)
    xml.unlink(missing_ok=True)
    seed = E("SEED", "1")
    r.test(hdl_toplevel=TOP, hdl_toplevel_lang="verilog", test_module=TESTS[kind], build_dir=out, seed=seed, results_xml=str(xml),
           extra_env={"CASE": json.dumps(case), "WORK": str(out), "SIDE": SIDE, "NPU": NPU, "MODEL": m4.MODEL, "PACK": str(m4.PACK),
                      "SAVED": str(int(any(p.startswith("+image=") for p in plus))), "PARAMS": json.dumps({k: int(v) for k, v in params.items()})},
           plusargs=[*([] if SIDE == "chan" else [f"+mem={mem}"]), f"+hm={mem}", f"+y={out}/y.hex", f"+trace={out}/trace.log", f"+pages={out}/pages.log",
                     f"+hostlog={out}/host.log", f"+nandlog={out}/nand.log", "+verilator+rand+reset+2", f"+verilator+seed+{seed}", *plus, *E("PLUS", "").split()])
    failed = not xml.exists() or any(c.find("failure") is not None or c.find("error") is not None for c in ElementTree.parse(xml).iter("testcase"))
    rows = json.loads(row.read_text()) if row.exists() else []
    return failed, rows if isinstance(rows, list) else [rows]


def note(kind, rows, failed, cmd, stamp, seconds):
    for x in rows:
        x |= {"passed": not failed, "command": cmd, "sources": stamp, "seconds": round(seconds)} | ({"note": E("NOTE")} if E("NOTE") else {})
    if rows and not E("PLUS"):
        keep(ROWS_OF[kind], rows)
    print("FAILED" if failed else "passed", f"{seconds:.0f} s", cmd, flush=True)


def main():
    kind, args = sys.argv[1], dict(a.split("=", 1) for a in sys.argv[2:])
    if kind == "stale":
        return stale()
    params = {k: args[k] for k in PARAMS if k in args}
    r, out, _lock = build(kind, params)
    if E("BUILD_ONLY"):
        return
    case = {k: v for k, v in args.items() if k not in PARAMS}
    os.environ.update(MODEL=case.get("MODEL", "m4"), PACK=case.get("PACK", "0"))
    stamp = {k: digest(sources() + scripts(k)) for k in TESTS}
    shutil.rmtree(out / "py", ignore_errors=True)               # a copy, so that nobody changes a test while it runs
    (out / "py").mkdir()
    for f in {f for k in TESTS for f in scripts(k, "chan")}:
        shutil.copy(f, out / "py")
    sys.path[1:1] = [str(out / "py")]
    import m4
    mem = out / f"{m4.MODEL}_{m4.PACK}.hex"
    if not mem.exists():
        m4.write_mem(mem)

    # Complete channel: the experts were written the day before, in a simulation of its own: new device, load, orderly stop.
    # What the core dies held then is where the others start.
    plus = []
    if SIDE == "chan" and case.get("CASE") not in FUNCTION and not E("NEW"):
        size = {k: v for k, v in params.items() if k in ("BANK_LG", "MEM_LG", "BLK_LG", "LB_W", "SPARES")} | {k: case[k] for k in ("MODEL", "PACK") if k in case}
        inside = [f for f in sources() if f.parent.name in ("hbf", "hbf_ecc", "hbf_boot", "hbf_top")]
        saved = out.parent / "_".join(["saved", digest(inside)] + [f"{k}{v}" for k, v in sorted(size.items())])
        if not saved.exists():
            t, first = time.time(), {**size, "CASE": "first"}
            failed, rows = simulate(r, out, "day", {"CASE": "first"}, params, mem, f"+keep={saved}.new")
            note("day", rows, failed, command("day", first), stamp["day"], time.time() - t)
            if failed:
                sys.exit(1)
            Path(f"{saved}.new").rename(saved)
        plus = [f"+image={saved}"]
    # one simulation for every combination
    lists, bad = {k: case[k].split(",") for k in LISTS if k in case}, 0
    for values in itertools.product(*lists.values()):
        one, t = {**case, **dict(zip(lists, values))}, time.time()
        failed, rows = simulate(r, out, kind, one, params, mem, *plus)
        note(kind, rows, failed, command(kind, {**one, **params}), stamp[kind], time.time() - t)
        bad += failed
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
