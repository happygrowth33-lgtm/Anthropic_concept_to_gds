#!/usr/bin/env python3
"""The small benches of the processor in the base die, written in SystemVerilog; no cocotb.

  python tb/soc/hbf/small.py link [--seeds 1-5] [--ops 2000]      serial wires: hbf_mcu_link, 16 x hbf_mcu_ch, registers that answer late, wrongly or never
  python tb/soc/hbf/small.py mid  [--seeds 1-5] [--ops 400]       hbf_mcu_mid between two hbf_die_aon: registers, download, heat, start and stop of the core
  python tb/soc/hbf/small.py core [--seeds 1-3]                   the processor with its core, its ROM, two versions of its image and four bad images (prog/)
  python tb/soc/hbf/small.py die                                  the real top of the die with 16 channels, light inside: every wire of the processor ends where it should
  --cdc         synchronisers draw lots (link: always). mid: then without the comparison with today's always-on part, which would draw other ones
  --build <folder>   default build/soc_hbf; --reuse   do not build again; --rtl <folder>   circuits in place of those of rtl/hbf; --mut <n>   see mutate.py
  --lint        only that
  -P NAME=VALUE      parameters of the bench
  CTL=<folder>       the work copy with rtl/soc/ctl_core.sv and third_party/, if it is another one
  DIE=<folder>       files of the die that are not in rtl/hbf yet
  RESULTS=<folder>   every run is written into soc_hbf_tests.json there; default results/
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SYNC = ["hbf_sync", "hbf_sync_rst", "hbf_sync_iso", "hbf_sync_req"]
FILES = {"link": ["hbf_mcu_pkg", *SYNC, "hbf_mcu_link", "hbf_mcu_ch"],
         "mid": ["hbf_die_pkg", "hbf_mcu_pkg", *SYNC, "hbf_sync_bus", "hbf_rst", "hbf_aon", "hbf_die_aon", "hbf_mcu_link", "hbf_mcu_ch", "hbf_mcu_win", "hbf_mcu_fw",
                 "hbf_mcu_heat", "hbf_mcu_mid"]}
FILES["core"] = [*FILES["mid"], "hbf_mcu_rom", "hbf_mcu"]
FILES["die"] = [*FILES["core"], "hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg", "hbf_fifo", "hbf_die_kit", "hbf_die_pins", "hbf_die_chain", "hbf_die_band", "hbf_base_die_ch", "hbf_base_die"]
CORE = ("core", "die")                                  # with the real core
DIE = [Path(os.environ["DIE"])] if os.environ.get("DIE") else []
CTL = Path(os.environ.get("CTL", ROOT))
OPT = os.environ.get("SIM_OPT", "-O1")                  # -O0: built in a third of the time, runs three times as long
QUIET = ["-Wall", "-Wno-fatal", *(f"-Wno-{w}" for w in "ZERODLY TIMESCALEMOD SYNCASYNCNET UNUSEDPARAM DECLFILENAME BLKSEQ PINCONNECTEMPTY PROCASSINIT UNUSEDSIGNAL WIDTHEXPAND WIDTHTRUNC".split())]


def build(kind, out, rtl=(), cdc=False, params=(), first=(), lint=False):
    """Returns the program. rtl: folders that are looked into before rtl/hbf; first: files in front of all others."""
    out.mkdir(parents=True, exist_ok=True)
    top = f"tb_mcu_{kind}"
    if kind == "die":                                   # the ports of the real channel with another inside
        text = next(f for d in [*rtl, *DIE, ROOT / "rtl/hbf"] if (f := Path(d) / "hbf_base_die_ch.sv").exists()).read_text()
        head = text[:text.index("\n);\n", text.index("module hbf_base_die_ch")) + 4]
        (out / "light").mkdir(exist_ok=True)
        (out / "light/hbf_base_die_ch.sv").write_text(head + (HERE / "ch_light.svh").read_text())
        rtl = [out / "light", *rtl, *DIE]
    files = [*first, *(next(f for d in [*rtl, ROOT / "rtl/hbf"] if (f := Path(d) / f"{m}.sv").exists()) for m in FILES[kind]), HERE / f"{top}.sv"]
    if kind in CORE:
        files[len(first):len(first)] = [ROOT / "rtl/ram_1r1w.sv", *core()[0]]
    cmd = ["verilator", "--binary", "--timing", "--assert", "-O3", "-j", os.environ.get("JOBS", "1"), *QUIET, "--timescale", "1ps/1ps", "--x-assign", "unique", "--x-initial", "unique",
           *(["-DHBF_CDC_RANDOM"] if cdc or kind == "link" else []), "--top-module", top, "--Mdir", str(out), "-CFLAGS", f"{OPT} -std=gnu++20 -fcoroutines", "-MAKEFLAGS", f"-s OPT_FAST={OPT} OPT_SLOW={OPT} OPT_GLOBAL={OPT}" + (" OBJCACHE=ccache" if os.environ.get("CCACHE_DIR") else ""),
           *([*(f"-I{i}" for i in core()[1]), "-Wno-lint", "-Wno-style", "-Wno-MULTIDRIVEN"] if kind in CORE else []), *(f"-G{p}" for p in params), *map(str, files)]
    if lint:
        cmd = ["--lint-only" if a == "--binary" else a for a in cmd[:cmd.index("-CFLAGS")]] + cmd[cmd.index("-MAKEFLAGS") + 2:]
    with open(out / "build.log", "w") as log:
        p = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)
    if p.returncode:
        text = (out / "build.log").read_text()
        print("\n".join([ln[:300] for ln in text.split("\n") if re.search(r"%Error|error:|undefined", ln)][:20]) or text[-2000:])
        raise SystemExit(f"{kind}: the build has failed")
    for f in out.glob("*.gch"):                         # 100 MB each, nobody needs them any more
        f.unlink()
    return out / f"V{top}"


def core():
    """Files of the core and folders of their includes."""
    lines = [ln.strip() for ln in (CTL / "rtl/soc/ctl.f").read_text().split("\n")]
    return ([CTL / ln for ln in lines if ln and ln[0] not in "#+/" and "pkt_if" not in ln], [CTL / ln[1:] for ln in lines if ln.startswith("+")])


def programs(out, bank=12):
    """Images for the bench `core`: two versions of the real one, one round of 5,000 cycles, and the bad ones."""
    spec = importlib.util.spec_from_file_location("fw", ROOT / "sw/hbf/build.py")
    fw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fw)
    out.mkdir(parents=True, exist_ok=True)
    for name, source, version in [("v1", "main.c", 0x10001), ("v2", "main.c", 0x20002), *((f"img_{n}", HERE / f"prog/img_{n}.S", 0x1234) for n in ("hang", "trap", "late", "wild"))]:
        files = ["crt0.S", source, "common.c"] if name[0] == "v" else [source]
        b = fw.image(fw.build(files, "image.ld", out / f"{name}.elf", [f"-DIMAGE_VERSION={version:#x}", "-DTICKS=5000"], f"--defsym=BANK={1 << bank}"))
        assert len(b) <= 1 << bank, name
        (out / f"{name}.hex").write_text("".join(f"{v:08x}\n" for v in fw.words(b)))


def run(prog, seed, ops=None, mut=None, limit=900, plus=()):
    """1 if it has passed, and what it has written."""
    cmd = ["stdbuf", "-oL", str(prog), f"+dir={prog.parent / 'prog'}", f"+verilator+seed+{seed}", "+verilator+rand+reset+2", *([f"+ops={ops}"] if ops else []), *([f"+mut={mut}", *(["+stop"] if mut else [])] if mut is not None else []), *plus]
    log = prog.parent / f"seed{seed}{'' if mut is None else f'_mut{mut}'}{''.join(plus).replace('+', '_').replace('=', '')}.log"     # can be read while it runs
    with open(log, "w") as f:
        try:
            subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, timeout=limit, cwd=prog.parent)
        except subprocess.TimeoutExpired:
            f.write("\nno end")
    text = log.read_text(errors="replace")
    if mut is not None:
        log.unlink()
    return bool(re.search(r"^PASSED", text, re.M)), "\n".join(ln for ln in text.split("\n") if ln and not ln.startswith("- "))


def sources(kind):
    """Check sum of the circuits and the bench."""
    h = hashlib.sha256()
    for f in [*(next(f for d in [*DIE, ROOT / "rtl/hbf"] if (f := d / f"{m}.sv").exists()) for m in FILES[kind]), HERE / f"tb_mcu_{kind}.sv", *(sorted((ROOT / "sw/hbf").glob("*.[cSh]")) if kind == "core" else [])]:
        h.update(f.read_bytes())
    return h.hexdigest()[:8]


def store(name, entry):
    f = Path(os.environ.get("RESULTS", ROOT / "results")) / "soc_hbf_tests.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    table = json.loads(f.read_text()) if f.exists() else {}
    table[name] = entry
    f.write_text("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(table[k])}" for k in sorted(table)) + "\n}\n")


def seeds(text):
    a = [int(x) for x in text.split("-")]
    return range(a[0], a[-1] + 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=FILES)
    ap.add_argument("--seeds", default="1-5")
    ap.add_argument("--ops", type=int)
    ap.add_argument("--cdc", action="store_true")
    ap.add_argument("--build", type=Path, default=Path(os.environ.get("BUILD_ROOT", ROOT / "build/soc_hbf")))
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--rtl", action="append", default=[])
    ap.add_argument("--mut", type=int)
    ap.add_argument("-P", action="append", default=[])
    ap.add_argument("--lines", type=int, default=14)
    ap.add_argument("--plus", default="", help="more plusargs of the bench, for example \"+part=2\"")
    ap.add_argument("--limit", type=int, default=900, help="seconds for one seed")
    ap.add_argument("--lint", action="store_true")
    a = ap.parse_args()
    out = (a.build / "_".join([a.kind, *(["cdc"] if a.cdc else []), *a.P])).resolve()
    t = time.time()
    if a.lint:
        build(a.kind, out, a.rtl, a.cdc, a.P, lint=True)
        print("\n".join(ln[:300] for ln in (out / "build.log").read_text().split("\n") if ln.startswith("%Warning")) or f"{a.kind}: lint clean")
        return 0
    prog = out / f"Vtb_mcu_{a.kind}" if a.reuse else build(a.kind, out, a.rtl, a.cdc, a.P)
    if a.kind == "core":
        programs(out / "prog")
    print(f"{a.kind}{' with random synchronisers' if a.cdc else ''}: built in {time.time() - t:.0f} s", flush=True)
    bad, table = 0, {"seeds": a.seeds, "passed": 0, "failed": [], "sources": sources(a.kind), "said": []}
    name = " ".join([f"python tb/soc/hbf/small.py {a.kind}", *(["--cdc"] if a.cdc else []), *([f"--ops {a.ops}"] if a.ops else []), *(f"-P {x}" for x in a.P), *([f'--plus "{a.plus}"'] if a.plus else [])])
    for s in seeds(a.seeds):
        t = time.time()
        ok, text = run(prog, s, a.ops, a.mut, a.limit, a.plus.split())
        lines = text.split("\n")
        bad += not ok
        table["passed"] += ok
        table["failed"] += [] if ok else [s]
        table["said"].append(f"seed {s}: " + " ".join(ln.strip() for ln in lines if not re.search(r"\$finish|PASSED|FAILED", ln))[:900])
        print(f"seed {s}: {'passed' if ok else 'FAILED'} ({time.time() - t:.0f} s)\n  " + "\n  ".join(lines[:a.lines] if not ok else lines[-4:]), flush=True)
    print(f"{a.kind}: seeds {a.seeds}, {'all passed' if not bad else f'{bad} failed'}")
    if a.mut is None:
        store(name, table)
    return bad


if __name__ == "__main__":
    sys.exit(main())
