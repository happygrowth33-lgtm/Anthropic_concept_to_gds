#!/usr/bin/env python3
"""Tests of the processor in the HBF base die at the level of the die (docs/design/hbf_ctl.md). The small benches beside it: link.sh (serial wires),
mid.sh (registers, download, heat, start and stop), core.py (the core with its programs).

  python tb/soc/hbf/run.py twin NCH=2          the die with the processor and the die without it on the same pins: every output is compared in every
                                               cycle while the tests of tb/hbf_die run
  python tb/soc/hbf/run.py func NCH=3          the tests of tb/hbf_die (stand-ins for the link core and the flash channel) with the new die alone

Settings of tb/hbf_die/run.py count here, too (TESTCASE, SEED, REUSE, BUILD_ONLY, PLUS, STOP, BUILD_ROOT, RESULTS, JOBS). Results go to
results/soc_hbf/ and never into those of tb/hbf_die.
  GO=<name>              the processor runs, from the first RESETSB_n on, the program prog/<name>.S out of its ROM; without GO it is held in reset
  DIE=<folder>           files of the die that are not in rtl/hbf yet
  CTL=<folder>           the work copy with rtl/soc/ctl_core.sv and third_party/, if it is another one
  NEW=0                  the die under test is today's die, to test the bench itself
  SWAP=<module>=<file>   for planted faults
"""
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OLD_REV = "a5ead2c"                                     # the die without a processor
sys.path.insert(0, str(ROOT / "tb/hbf_die"))
spec = importlib.util.spec_from_file_location("die_run", ROOT / "tb/hbf_die/run.py")
die = importlib.util.module_from_spec(spec)
spec.loader.exec_module(die)

NEW = os.environ.get("NEW", "1") != "0"
GO = os.environ.get("GO")
CTL = Path(os.environ.get("CTL", ROOT))
DIE = [f.stem for f in die.MINE]
# Small memories, a watchdog that bites after 0.1 ms: a die test sees some 100 us.
SIZES = ".BANK_LG(9), .WD_START(10000), .LIFE(4000), "
PINS = (".ts(mcu_ts), .test_en(1'b0), .tck(1'b0), .tms(1'b0), .trst_n(1'b0), .tdi(1'b0), .tdo(), .tdo_oe(), .uart_rx(1'b1), .uart_tx(), ")


def old(name):
    """A file of the die level as it was before."""
    return subprocess.run(["git", "-C", str(ROOT), "show", f"{OLD_REV}:rtl/hbf/{name}.sv"], capture_output=True, text=True, check=True).stdout


def new(name):
    more = os.environ.get("DIE")
    f = Path(more) / f"{name}.sv" if more else None
    return f if f and f.exists() else ROOT / f"rtl/hbf/{name}.sv"


def today(build):
    """Today's die under other names, old_*: every module that differs from the one under test, and those that hold one of them."""
    text = {m: old(m) for m in DIE}
    now = {m: f.read_text() for m in DIE if (f := new(m)).exists()}
    other = {"hbf_base_die"} | {m for m in DIE if NEW and now.get(m) != text[m]}
    while more := {m for m in DIE if m not in other and any(re.search(rf"\b{o}\b\s*(#|u_|import|::)", text[m]) for o in other)}:
        other |= more
    files = []
    for m in DIE:                                       # in the order of the list: packages first
        if m in other:
            t = text[m]
            for o in other:
                t = re.sub(rf"\b{o}\b", f"old_{o}", t)
            files.append(put(build / f"old_{m}.sv", t))
    print("today's die:", *sorted(f"old_{m}" for m in other))
    return files


def put(f, text):
    if not f.exists() or f.read_text() != text:         # unchanged files keep their date
        f.write_text(text)
    return f


def replaced(text, a, b, where):
    assert text.count(a) == 1, f"{where}: {text.count(a)} times {a}"
    return text.replace(a, b)


def processor():
    """Core and processor; their includes."""
    files, inc = [], []
    for line in (CTL / "rtl/soc/ctl.f").read_text().split("\n"):
        line = line.strip()
        if line.startswith("+"):
            inc.append(CTL / line[1:])
        elif line and line[0] not in "#/" and "pkt_if" not in line:
            files.append(CTL / line)
    hbf = ROOT / "rtl/hbf"
    files += [hbf / "hbf_mcu_pkg.sv", *(f for f in sorted(hbf.glob("hbf_mcu*.sv")) if f.stem not in ("hbf_mcu_pkg", "hbf_mcu_rom"))]
    return files, inc


def rom(build):
    """The program as a ROM, made with the build script of the firmware."""
    spec = importlib.util.spec_from_file_location("fw", ROOT / "sw/hbf/build.py")
    fw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fw)
    if not GO:
        return ROOT / "rtl/hbf/hbf_mcu_rom.sv"
    build.mkdir(parents=True, exist_ok=True)
    blob = fw.build([HERE / f"prog/{GO}.S"], "rom.ld", build / "rom.elf", [])
    return put(build / "hbf_mcu_rom.sv", fw.rom_sv(fw.words(blob + bytes(4096 - len(blob)))))


def changed(files, kind, build):
    """What is built in place of the sources of tb/hbf_die."""
    build.mkdir(parents=True, exist_ok=True)
    out = []
    for f in files:
        if f.stem.startswith("hbf_mcu"):
            continue
        if NEW and f.stem in DIE:
            f = new(f.stem)
            if GO and f.stem == "hbf_base_die":         # STRAP[0] of the processor alone: the tests look at the pins
                f = put(build / f.name, replaced(f.read_text(), ".vdd_ok, .strap,\n", ".vdd_ok, .strap(strap | 4'd1),\n", f.name))
        if f.stem == "tb_die":
            text = f.read_text()
            if NEW:
                text = replaced(text, ".STAGES(STAGES)) u_die (\n", f"{SIZES}.STAGES(STAGES)) u_die (\n        {PINS}\n", f.name)
                text = replaced(text, "    initial refclk = 1'b0;\n", "    initial refclk = 1'b0;\n    logic [15:0][9:0] mcu_ts;\n    assign mcu_ts = '0;\n", f.name)
                out += [*processor()[0], ROOT / "rtl/ram_1r1w.sv", rom(build)]
            f = put(build / f.name, text)
        if f.stem == "channel_light" and kind == "twin":
            # Both dies hold one of these. Their random numbers have to be the same: made from the time.
            text = f.read_text().replace("$urandom()", "twin_random::draw()").replace("$urandom_range(", "twin_random::below(")
            out.append(HERE / "twin_random.sv")
            f = put(build / f.name, text)
        out.append(f)
    if kind == "twin":
        out += [*today(build), HERE / "die_twin.sv"]
    seen = set()
    return [f for f in out if not (f in seen or seen.add(f))]


def main():
    kind = sys.argv[1]
    assert kind in ("twin", "func"), kind
    die.BUILD = Path(os.environ.get("BUILD_ROOT", ROOT / "build/soc_hbf")) / "_".join([kind] + [GO] * bool(GO) + ["today"] * (not NEW))
    die.OUT = Path(os.environ.get("RESULTS", ROOT / "results/soc_hbf"))
    die.OUT.mkdir(parents=True, exist_ok=True)
    runner = die.get_runner

    def tuned(name):
        r = runner(name)
        build = r.build

        def mine(**kw):
            kw["sources"] = changed(list(kw["sources"]), kind, die.BUILD / "made")
            if NEW:
                kw["includes"] = [*kw["includes"], *processor()[1]]
            kw["build_args"] = [*kw["build_args"], "-Wno-fatal", "-Wno-lint", "-Wno-style", "-Wno-TIMESCALEMOD", "-Wno-SYNCASYNCNET", "-Wno-MODDUP"]
            if kind == "twin":                          # both dies have to see a level at the same time, and start from the same contents
                kw["defines"] = {k: v for k, v in kw["defines"].items() if k != "HBF_CDC_RANDOM"}
            return build(**kw)
        r.build = mine
        return r
    die.get_runner = tuned
    if kind == "twin":
        os.environ["PLUS"] = (os.environ.get("PLUS", "") + " +verilator+rand+reset+0").strip()
    sys.argv[1] = "func"
    return die.main()


if __name__ == "__main__":
    sys.exit(main())
