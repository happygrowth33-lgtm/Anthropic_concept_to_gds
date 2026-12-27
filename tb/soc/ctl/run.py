#!/usr/bin/env python3
"""Build and run one group of tests of the controller with Verilator + cocotb.

  python tb/soc/ctl/run.py frame  [PKT=0]        processor, map, debugger, watchdog, serial line, pins, register bus, resets
  python tb/soc/ctl/run.py boot                  the ROM: every way to start, damaged programs
  python tb/soc/ctl/run.py packet                packet interface: records, places, counters, events, registers of the nodes, window into HBM
  python tb/soc/ctl/run.py dma                   registers of the copy commands (dma_regs behind reg_cdc)
  python tb/soc/ctl/run.py firmware              the whole tile (ctl_tile) with the program sw/ctl: step tables of two models, start, events
  python tb/soc/ctl/run.py mini                  controller RTL, 3x4 demo tables with modeled endpoints (CASE=demo_a_w1 for one case)
  python tb/soc/ctl/run.py die                   demo tables with RTL control mesh, live numerical endpoints and DIE_IMAGES
  python tb/soc/ctl/run.py care                  the whole tile: flash care, lost pages, copies, start of the base dies

  CASE=<regular expression>   only the tests with matching names
  SEED=<number>               or <first>-<last>, one run after the other
  KEEP=1                      use the simulator that is there if its sources are the same;  BUILD_ONLY=1 build it and stop
  RTL=<folder>                files found there replace the ones of the same name (planted faults, see mutate.py)
  BUILD_ROOT, RESULTS_DIR     where the simulator and the results go;  SLOT=<command> put before builds and runs

What passed and failed is kept in results/soc_ctl_tests.json, for the last run of every command."""
import fcntl
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[3]
HERE = ROOT / "tb/soc/ctl"
RES = Path(os.environ.get("RESULTS_DIR", ROOT / "results"))
sys.path.insert(0, str(HERE))
from tools import WARN  # noqa: E402

KINDS = {"die": "mini_ctl", "mini": "mini_ctl", "frame": "test_frame", "boot": "test_boot", "packet": "test_packet", "firmware": "test_firmware", "care": "test_care", "dma": "test_dma_regs"}
# Verilator's own words about files of others, and about the bench
QUIET = ["-Wno-fatal", "-Wno-TIMESCALEMOD", "-Wno-PROCASSINIT", "-Wno-PINMISSING", "-Wno-SYNCASYNCNET", "-Wno-WIDTHEXPAND", "-Wno-WIDTHTRUNC", "-Wno-UNOPTFLAT", "-Wno-REDEFMACRO", "-Wno-GENUNNAMED", "-Wno-UNDRIVEN"]


def files(kind):
    """Files and include folders of the block (rtl/soc/ctl.f), then the bench."""
    src, inc = [], []
    if kind == "dma":
        src = [ROOT / f"rtl/soc/{n}.sv" for n in ("ctl_sync", "reg_cdc", "dma_regs")]
        if os.environ.get("RTL"):
            other = {f.name: f for f in Path(os.environ["RTL"]).glob("*.sv")}
            src = ([other["tb_fault.sv"]] if "tb_fault.sv" in other else []) + [other.get(f.name, f) for f in src]
        return src + [HERE / "tb_dma_regs.sv"], inc
    lists = ["rtl/soc/ctl.f"] + (["rtl/soc/dma_regs.f"] if (ROOT / "rtl/soc/dma_regs.f").exists() else [])
    for l in "\n".join((ROOT / f).read_text() for f in lists).splitlines():
        l = l.split("#")[0].strip()
        if l.startswith("+"): inc.append(ROOT / l[1:])
        elif l and ROOT / l not in src: src.append(ROOT / l)
    if os.environ.get("RTL"):
        other = {f.name: f for f in Path(os.environ["RTL"]).glob("*.sv")}
        src = ([other["tb_fault.sv"]] if "tb_fault.sv" in other else []) + [other.get(f.name, f) for f in src]
    if kind == "die":
        src += [ROOT / f"rtl/soc/{n}.sv" for n in ("soc_rec_pkg", "mesh_pkg", "soc_sync", "link_hello", "link_word", "ss_port", "own_port", "mesh_router", "mesh_node")]
        src.append(HERE.parent / "die/mini_mesh.sv")
    return src + [HERE / "tb_ctl.sv"], inc


def digest(fs):
    code = lambda f: b" ".join(re.sub(rb"/\*.*?\*/|//[^\n]*", b" ", f.read_bytes(), flags=re.S).split())
    return hashlib.sha256(b"".join(map(code, fs))).hexdigest()[:8]


def results(xml):
    out = {}
    for t in ElementTree.parse(xml).iter("testcase"):
        out[t.get("name")] = "failed" if t.find("failure") is not None or t.find("error") is not None else "skipped" if t.find("skipped") is not None else "passed"
    return out


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    tile = kind in ("firmware", "care", "mini", "die")
    if kind in ("mini", "die"): params["MINI"] = "1"
    top = "tb_dma_regs" if kind == "dma" else "tb_ctl"
    tag = "_".join(["dma" if kind == "dma" else "tile" if tile else "ctl"] + [f"{k}{v}" for k, v in params.items()]) + os.environ.get("NAME", "")
    if kind == "die": tag += "_mesh"
    if tile: params = {"SLOW_LIMITS": "1", "WD_START": str(1 << 26), **params}
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/soc_ctl")) / tag
    build.mkdir(parents=True, exist_ok=True)
    src, inc = files(kind)
    vlt = build / "public.vlt"
    vlt.write_text('`verilator_config\npublic_flat_rw -module "' + top + '" -var "*"\n')
    r = get_runner("verilator")
    commands = r._build_command
    slot = os.environ.get("SLOT")
    r._build_command = lambda: [([slot] if slot else []) + [str(vlt) if a == "--public-flat-rw" else os.environ.get("JOBS", "1") if c[i - 1] == "-j" else a for i, a in enumerate(c)] for c in commands()]
    hdl, stamp = digest(src), build / "sources"
    lock = open(build / "lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)                        # who comes while another run builds here waits until the simulator is there
    if os.environ.get("KEEP") and stamp.exists() and stamp.read_text() != hdl and (build / "old_ok").exists():
        print(f"runs on the simulator of the sources {stamp.read_text()}, although they are {hdl} now")
        hdl = stamp.read_text()
    if not (os.environ.get("KEEP") and stamp.exists() and stamp.read_text() == hdl):
        stamp.unlink(missing_ok=True)
        r.build(sources=src, includes=inc, defines={"RVFI": 1, **({"DIE_MESH": 1} if kind == "die" else {}), **({"TILE": 1} if tile else {}), **({"FAULTS": 1} if os.environ.get("RTL") else {})}, hdl_toplevel=top, build_dir=build, parameters=params, always=True, log_file=str(build / "build.log"),
                build_args=WARN + QUIET + ["--timing", "--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique", "-CFLAGS", os.environ.get("SIM_OPT", "-O1") + " -std=gnu++20 -fcoroutines"])
        stamp.write_text(hdl)
        for g in build.glob("*.gch"): g.unlink()                 # compiled headers, 200 MB, of use only while it builds
    lock.close()
    if os.environ.get("BUILD_ONLY"): return
    if kind == "die" and not os.environ.get("DIE_IMAGES"):
        sys.exit("die needs DIE_IMAGES from tb/soc/die/flash_image.py")
    seeds = [int(s) for s in os.environ.get("SEED", "1").split("-")]
    sim = build
    if os.environ.get("WORKDIR"):                           # several runs of one simulator at a time: files of their own
        build = build / os.environ["WORKDIR"]
        build.mkdir(exist_ok=True)
    env = {"WORK": str(build), "PARAMS": ",".join(f"{k}={v}" for k, v in params.items()), "KIND": kind}
    if tile:
        env["FW"] = os.environ.get("FW") or str(build / "fw")
        if not os.environ.get("FW"): subprocess.run([sys.executable, str(ROOT / "sw/ctl/build.py"), "--out", env["FW"]], check=True)
        (build / "rom.hex").write_text("0\n" * 1024)
    sys.path[1:1] = [str(HERE)]
    passed, failed = 0, []
    for seed in range(seeds[0], seeds[-1] + 1):
        # cocotb derives a separate RNG seed from each test name. Use one
        # common input seed for both wave counts and the software comparison.
        if kind in ("mini", "die"): env["MINI_SEED"] = str(seed)
        xml = build / f"{kind}.xml"
        xml.unlink(missing_ok=True)
        log = build / f"{kind}_{seed}.log"
        try:
            r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=KINDS[kind], build_dir=sim, test_dir=build, extra_env=env, seed=seed, test_filter=os.environ.get("CASE"), results_xml=str(xml),
                   plusargs=["+verilator+rand+reset+2", f"+verilator+seed+{seed}", f"+rom={build}/rom.hex", f"+ram={build}/ram.hex", f"+dump={build}/dump.hex", f"+bus={build}/bus.hex", f"+trace={build}/trace.txt", f"+fault={os.environ.get('FAULT', 0)}"],
                   log_file=str(log), test_args=[])
        except (SystemExit, RuntimeError) as e:
            print("run:", e)
        text = log.read_text() if log.exists() else ""
        for l in text.splitlines():
            if "NUMBER" in l: print(f"seed {seed}: {l.split('NUMBER')[1].strip()}")
        if not xml.exists():
            failed.append(f"simulation died, seed {seed}")
            print("\n".join(text.splitlines()[-15:]))
            continue
        t = results(xml)
        passed += sum(s == "passed" for s in t.values())
        bad = [n for n, s in t.items() if s == "failed"]
        failed += [f"{n}, seed {seed}" for n in bad]
        print(f"seed {seed}: {sum(s == 'passed' for s in t.values())} passed, {len(bad)} failed {bad}", flush=True)
        if bad: print("\n".join(l[:400] for l in text.splitlines() if re.search(r"Error|assert|rules broken|Wrong", l))[:3000])
    if not os.environ.get("RTL") and not os.environ.get("CASE"):
        RES.mkdir(parents=True, exist_ok=True)
        f = RES / "soc_ctl_tests.json"
        rows = json.loads(f.read_text()) if f.exists() else {}
        rows[" ".join(["python tb/soc/ctl/run.py", *sys.argv[1:]])] = {"seeds": f"{seeds[0]}-{seeds[-1]}", "passed": passed, "failed": failed, "sources": hdl}
        f.write_text("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n")
    print(f"{passed} passed, {len(failed)} failed", failed)
    sys.exit(bool(failed) or not passed)


if __name__ == "__main__":
    main()
