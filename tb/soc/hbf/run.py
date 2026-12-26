#!/usr/bin/env python3
"""Tests of the processor in the HBF base die at the level of the die (docs/design/hbf_ctl.md). The small benches beside it: small.py.

  python tb/soc/hbf/run.py twin NCH=2          the die with the processor and the die without it on the same pins: every output is compared in every
                                               cycle while the tests of tb/hbf_die run. With GO=rom_wild or rom_busy only the tests count
  python tb/soc/hbf/run.py func NCH=3          the tests of tb/hbf_die (stand-ins for the link core and the flash channel) with the new die alone

  python tb/soc/hbf/run.py real NCH=2 PL_LG=4 BLK_LG=4 LB_W=2 SPARES=2 AREA_LG=10 BOOT_LIMIT=200000
                                               the tests of tb/hbf_die with the real flash channels (hbf_channel): what the host reads is what it has written

Settings of tb/hbf_die/run.py count here, too (TESTCASE, SEED, REUSE, BUILD_ONLY, PLUS, STOP, BUILD_ROOT, RESULTS, JOBS). Results go to
results/soc_hbf/ and never into those of tb/hbf_die.
  GO=<name>              the processor runs, from the first RESETSB_n on, the program prog/<name>.S out of its ROM; without GO it is held in reset.
                         All of them are in the same build, so REUSE=1 works for every one
  TESTCASE=test_heat_core_dies   test_heat once more, but the heat comes from the sensor of a core die (alone)
  FAULTS=1               the planted faults of mutate.py are built in; MUT=<n> switches one on
  DIE=<folder>           files of the die that are not in rtl/hbf yet
  CTL=<folder>           the work copy with rtl/soc/ctl_core.sv and third_party/, if it is another one
  NEW=0                  the die under test is today's die, to test the bench itself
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
PROGRAMS = ["", "rom_wild", "rom_hang", "rom_busy"]     # number in +go: 0 held in reset
GO = os.environ.get("GO", "")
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
    """A ROM that holds the one of rtl/hbf and all programs of this folder; +go=<number> says which."""
    spec = importlib.util.spec_from_file_location("fw", ROOT / "sw/hbf/build.py")
    fw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fw)
    build.mkdir(parents=True, exist_ok=True)
    real = {int(a): int(v, 16) for a, v in re.findall(r"10'd(\d+): v = 32'h(\w+);", (ROOT / "rtl/hbf/hbf_mcu_rom.sv").read_text())}
    rows = ""
    for k, name in enumerate(PROGRAMS):
        w = [real.get(i, 0) for i in range(1024)]
        if name:
            blob = fw.build([HERE / f"prog/{name}.S"], "rom.ld", build / f"{name}.elf", [])
            w = fw.words(blob + bytes(4096 - len(blob)))
        rows += "".join(f"        m[{k}][{i}] = 32'h{v:08x};\n" for i, v in enumerate(w) if v)
    return put(build / "hbf_mcu_rom.sv", f"""// made by tb/soc/hbf/run.py: the ROM and programs that behave badly
package mcu_go;
    function automatic int get(); int v; if (!$value$plusargs("go=%d", v)) v = 0; return v; endfunction
    int n = get();
endpackage
module hbf_mcu_rom (input wire clk, input wire re, input wire [9:0] a, output logic [31:0] q);
    logic [31:0] m [{len(PROGRAMS)}][1024];
    initial begin
        for (int k = 0; k < {len(PROGRAMS)}; k++) for (int i = 0; i < 1024; i++) m[k][i] = '0;
{rows}    end
    always_ff @(posedge clk) if (re) q <= m[mcu_go::n][a];
endmodule
""")


def faults(build):
    """The circuits with the planted faults of mutate.py behind switches: name -> file, the package first."""
    sys.path.insert(1, str(HERE))
    spec = importlib.util.spec_from_file_location("soc_mutate", HERE / "mutate.py")
    mutate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mutate)
    out = {}
    for bench in ("link", "mid"):
        mutate.planted(bench, build / f"mut_{bench}")
        for f in (build / f"mut_{bench}").glob("*.sv"):
            out[f.stem] = f
    return out


def changed(files, kind, build):
    """What is built in place of the sources of tb/hbf_die."""
    build.mkdir(parents=True, exist_ok=True)
    out = []
    for f in files:
        if f.stem.startswith("hbf_mcu"):
            continue
        if NEW and f.stem in DIE:
            f = new(f.stem)
            if f.stem == "hbf_base_die":                # STRAP[0] of the processor alone: the tests look at the pins
                f = put(build / f.name, replaced(f.read_text(), ".vdd_ok, .strap,\n", ".vdd_ok, .strap(strap | 4'(mcu_go::n != 0)),\n", f.name))
        if f.stem == "tb_die":
            text = f.read_text()
            if NEW:
                text = replaced(text, ".STAGES(STAGES)) u_die (\n", f"{SIZES}.STAGES(STAGES)) u_die (\n        {PINS}\n", f.name)
                text = replaced(text, "    initial refclk = 1'b0;\n", """    initial refclk = 1'b0;
    // +ts=1: the heat comes from a core die, over its sensor, and not over tj
    bit by_ts = 0;
    logic [15:0][9:0] mcu_ts;
    initial by_ts = $test$plusargs("ts=1");
    always_comb begin mcu_ts = '0; if (by_ts) mcu_ts[11] = {2'b01, tj}; end
""", f.name)
                text = replaced(text, ".tj, .temp_range,", ".tj(by_ts ? 8'd60 : tj), .temp_range,", f.name)
                swap = faults(build) if os.environ.get("FAULTS") else {}
                cpu = [swap.get(x.stem, x) for x in processor()[0]]
                ram = [] if any(x.stem == "ram_1r1w" for x in out) else [ROOT / "rtl/ram_1r1w.sv"]
                out = [rom(build), *([swap["mutant"]] if swap else []), *out, *cpu, *ram]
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


def tests(build):
    """The tests of tb/hbf_die, but the offsets of the processor's words for the host are not among those that have to read as 0."""
    build.mkdir(parents=True, exist_ok=True)
    text = replaced((die.HERE / "test_die.py").read_text(), "if not 0x300 <= a < 0x320]", "if not 0x280 <= a < 0x320]", "test_die.py")
    heat = text[text.index("async def test_heat(dut):"):]
    heat = heat[:heat.index("\n@cocotb.test()")]
    heat = replaced(heat, "async def test_heat(", "async def test_heat_core_dies(", "test_heat")
    heat = replaced(heat, 'Timer(300, "ns")', 'Timer(6, "us")', "test_heat")           # sixteen sensors, one after the other
    put(build / "test_soc_die.py", text + "\n\n@cocotb.test()\n" + heat)
    os.environ["PYTHONPATH"] = f"{build}:{os.environ.get('PYTHONPATH', '')}"
    os.environ["MODULE"] = "test_soc_die"
    if os.environ.setdefault("TESTCASE", ",".join(re.findall(r"^async def (test_\w+)", text, re.M))) == "test_heat_core_dies":
        os.environ["PLUS"] = os.environ.get("PLUS", "") + " +ts=1"


def main():
    kind = sys.argv[1]
    assert kind in ("twin", "func", "real"), kind
    die.BUILD = Path(os.environ.get("BUILD_ROOT", ROOT / "build/soc_hbf")) / "_".join([kind] + ["faults"] * bool(os.environ.get("FAULTS")) + ["today"] * (not NEW))
    die.OUT = Path(os.environ.get("RESULTS", ROOT / "results/soc_hbf"))
    die.OUT.mkdir(parents=True, exist_ok=True)
    if NEW and kind != "real":
        tests((die.BUILD / "made").resolve())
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
    plus = [os.environ.get("PLUS", ""), f"+go={PROGRAMS.index(GO)}", f"+mut={os.environ.get('MUT', 0)}", *(["+verilator+rand+reset+0"] if kind == "twin" else []),
            *(["+alone"] if GO in ("rom_wild", "rom_busy") or "+ts=1" in os.environ.get("PLUS", "") else [])]
    os.environ["PLUS"] = " ".join(plus).strip()
    sys.argv[1] = "real" if kind == "real" else "func"
    return die.main()


if __name__ == "__main__":
    sys.exit(main())
