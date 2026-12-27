#!/usr/bin/env python3
"""Build and run the tests of the die level of the HBF base die with Verilator + cocotb.

  python tb/hbf_die/run.py rst   NCH=3        the resets alone: hbf_rst, hbf_aon and the reset roots of the channels; builds in a minute
  python tb/hbf_die/run.py review             the same with the real registers of the channels (hbf_csr): questions of two outside reviews
  python tb/hbf_die/run.py parts              the keeper of the FDI and the multiplexer of the sideband alone, to the cycle and to the bit
  python tb/hbf_die/run.py func  NCH=3        function, with small stand-ins for the link core and the flash channel
  python tb/hbf_die/run.py link  NCH=2        what needs the real link core (rtl/link and the open core below it)
  python tb/hbf_die/run.py stack NCH=16       the same parts, all channels at once; channel and NPU end are compiled once each
  python tb/hbf_die/run.py npu   NCH=2        like stack, but at the NPU side stands the compute die's own end of the link (npu_host) and not the open core;
                                              TESTCASE=test_stack with NCH=16: all channels at once, with the real link ends of both dies
  python tb/hbf_die/run.py real  NCH=1 PL_LG=4 BLK_LG=4 LB_W=2 SPARES=2 AREA_LG=10 BOOT_LIMIT=200000
                                              the real flash channel and a model of the core dies, only the link core is a stand-in
  python tb/hbf_die/run.py package ...          all-channel model transfers with the compute host, see tb/soc/die/README.md
  python tb/hbf_die/run.py whole NCH=2 PL_LG=4 BLK_LG=4 LB_W=2 SPARES=2 AREA_LG=10 BOOT_LIMIT=200000 STAGES=4
                                              every part is the real one except PHYs and core dies; compiled like stack. STAGES: the registers on the way
                                              to the core dies, 4 on the die and none if it is left out
  python tb/hbf_die/run.py lint NCH=2         lint of the complete die, with the real flash channel; warnings about files of the die level count
  python tb/hbf_die/run.py list               names of the tests
  python tb/hbf_die/run.py check              do the kept results belong to the sources and tests as they are now?

  TESTCASE=<name>,...         some tests only
  SEED=<n> or <a>-<b>         other random numbers, one run after the other
  REUSE=1                     run what was built before
  BUILD_ONLY=1                build and stop
  PLUS=<plusargs>             handed to the simulator, see mutate.py; STOP=1 ends with the first test that fails
  MODULE=<python module>      other tests, for a look at something; TESTCASE names them. Not kept
  TRACE=1                     waveforms in <build>/<test>.vcd (a build of its own, without the wide data)
  SWAP=<module>=<file>        this file in place of the one of the module, for planted faults. Has a build of its own, results are not kept
  WAY_PS=<ps>                 the wires between the always-on part and the channels take so long, each way (tb/hbf_die_parts/way.sv)
  ADAPTER=<folder>            the die-to-die adapter, if it is not in rtl/ucie: <folder>/rtl/ucie and <folder>/tb/ucie/adapter are used
  LINK=<folder>               another AXI-over-UCIe link: <folder>/rtl/link in place of rtl/link. Has builds and results of its own
  LCLK=500, LCLK=250          clock of the RDI in MHz for speed grades 2 and 1 in place of 1,000, next to a reference clock of 200 MHz. Results
                              of its own, same build
  AS_READ=1                   func only: the files of this level as the synthesis has read them (as_read.py). Has builds and results of its own

BUILD_ROOT, JOBS and SIM_OPT as in tb/run.py. What passed and failed is kept in results/hbf_die_tests.json.
"""
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

import as_read

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
BUILD = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_die"))
OUT = Path(os.environ.get("RESULTS", ROOT / "results"))
UCIE = Path(os.environ.get("ADAPTER", ROOT))
LINK = Path(os.environ.get("LINK", ROOT))
AOU = ROOT / "third_party/tt-oca-harness-aou/RTL"
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]
MODULE = {"rst": ["test_rst"], "review": ["test_review_rst"], "parts": ["test_parts"], "func": ["test_die"], "link": ["test_die_link"],
          "stack": ["test_die_stack", "test_die_link"], "npu": ["test_die_stack", "test_die_link"], "real": ["test_die_real"],
          "whole": ["test_die_whole"], "package": ["test_package"]}
TOP = {"rst": "tb_rst", "review": "review_rst", "parts": "tb_parts"}         # all others: tb_die
BLOCKS = ["hbf_base_die_ch", "npu_end"]                 # used NCH times,
HIER = ("stack", "npu", "whole", "package")                        # in these each of them is compiled once
LABEL = f"LINK={LINK.name}"                             # marks results with another link
AS_READ = bool(os.environ.get("AS_READ"))

ADAPTER = [UCIE / f"rtl/ucie/ucie_adapter{n}.sv" for n in ("_pkg", "_tx", "_rx", "_sb", "_lsm", "", "_wrap")]
MINE = [ROOT / f"rtl/hbf/{n}.sv" for n in (
    "hbf_sbreg_pkg", "hbf_sync", "hbf_sync_iso", "hbf_sync_rst", "hbf_sync_req", "hbf_sync_bus", "hbf_rst", "hbf_aon", "hbf_die_pkg", "hbf_die_aon",
    "hbf_die_band", "hbf_fifo", "hbf_die_pins", "hbf_die_chain", "hbf_sbreg_mux", "hbf_sbreg", "hbf_sbreg_host", "hbf_base_die_fdi", "hbf_way",
    "hbf_base_die_ch", "hbf_base_die")]
PKG = [ROOT / f"rtl/hbf/{n}.sv" for n in ("hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg")]


def link_core():
    """The open link core; its package first, only files that hold modules."""
    files = [AOU / "packet_def_pkg.sv"]
    for sub in ("", "AXI4MUX_3X1", "LIB", "LIB/ASYNC_APB_BRIDGE"):
        files += [f for f in sorted((AOU / sub).glob("*.*v")) if f not in files]
    return files + sorted((LINK / "rtl/link").glob("hbf_*.sv"))                 # the other files there belong to the compute die


def link_of(kind):
    """The link of both dies in this bench, and who writes down which end is Active first."""
    if kind in ("func", "real"):
        return [AOU / f"{n}.sv" for n in ("packet_def_pkg", "AOU_FDI_BRINGUP_CTRL", "AOU_TX_FDI_IF")] + [HERE / "link_light.sv"]
    files = link_core()
    if kind in ("npu", "package"):
        files = [f for f in files if f.stem != "hbf_link_host"] + sorted((LINK / "rtl/link").glob("npu_host*.sv")) + [HERE / "npu_host_axi.sv"]
    return files + [HERE / "start_watch.sv"] * (kind not in ("whole", "package"))


def flash_channel():
    """The real one: packages, then all other files of rtl/hbf that do not belong to the die level."""
    hbf = ROOT / "rtl/hbf"
    first = [hbf / f"{n}.sv" for n in ("hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg", "hbf_boot_pkg", "hbf_wr_pkg")] + [ROOT / "rtl/hbf_ecc/bch_code_pkg.sv"]
    return first + [f for f in [*sorted(hbf.glob("*.sv")), *(ROOT / f"rtl/hbf_ecc/{n}.sv" for n in ("bch_root", "bch_dec", "bch_dec_seq", "bch_enc"))]
                    if f not in [*first, *MINE]]


def sources(kind):
    if kind == "rst":
        return [HERE / "lint.vlt", *(f for f in MINE if f.stem in ("hbf_sync", "hbf_sync_rst", "hbf_rst", "hbf_aon")), HERE / "tb_rst.sv"]
    if kind == "review":
        return ([HERE / "lint.vlt", *PKG] + [ROOT / f"rtl/hbf/{n}.sv" for n in ("hbf_rr", "hbf_csr_tmr", "hbf_csr_job", "hbf_csr_regs", "hbf_csr")]
                + [f for f in MINE if f.stem in ("hbf_sync", "hbf_sync_iso", "hbf_sync_rst", "hbf_rst", "hbf_aon")] + [HERE / "review_rst.sv"])
    if kind == "parts":
        return ([HERE / "lint.vlt"] + [f for f in MINE if f.stem in ("hbf_sbreg_pkg", "hbf_sync", "hbf_sync_iso", "hbf_sbreg_mux", "hbf_base_die_fdi")]
                + [AOU / "packet_def_pkg.sv", AOU / "AOU_FDI_BRINGUP_CTRL.sv", UCIE / "tb/ucie/adapter/link_rules.sv", HERE / "phy_model.sv",
                   HERE / "tb_parts.sv"])
    if kind in ("real", "whole", "package"):               # the RAMs of the first forget without power
        ram = ROOT / ("tb/hbf_top/ram_1r1w.sv" if kind == "real" else "rtl/ram_1r1w.sv")
        channel, dies = [ram, *flash_channel()], [ROOT / "tb/hbf_boot/nand_full.sv", HERE / "dies_real.sv"]
    else:
        channel, dies = [ROOT / "rtl/ram_1r1w.sv", *PKG, HERE / "channel_light.sv"], [HERE / "dies_light.sv"]
    return ([HERE / "lint.vlt"] + link_of(kind) + ADAPTER + channel + MINE
            + [UCIE / "tb/ucie/adapter/link_rules.sv", HERE / "phy_model.sv", HERE / "npu_end.sv", *dies, HERE / "tb_die.sv"])


def far(files, build, ps):
    """The sources with a band whose wires to and from the always-on part need `ps` picoseconds."""
    band = ROOT / "rtl/hbf/hbf_die_band.sv"
    head, body = band.read_text().split("\n);\n", 1)
    body = re.sub(r"\b(m_all|m_cmd|s_rsp)\b", r"\1_w", body)
    ways = """
    all_t m_all_w; cmd_t [FAR-1:0] m_cmd_w; rsp_t [1:0] s_rsp_w;
    way #(.W($bits(all_t)), .CK($bits(all_t) - 1)) u_w0 (.d(m_all), .q(m_all_w));
    way #(.W(FAR * $bits(cmd_t))) u_w1 (.d(m_cmd), .q(m_cmd_w));
    way #(.W(2 * $bits(rsp_t))) u_w2 (.d(s_rsp), .q(s_rsp_w));
"""
    copy = build / "hbf_die_band.sv"
    copy.write_text(f"{head}\n);{ways}{body}")
    way = build / "way.sv"
    way.write_text((ROOT / "tb/hbf_die_parts/way.sv").read_text().replace("`HBF_WAY_PS", ps))
    return [y for f in files for y in ([way, copy] if f == band else [f])]


def lint(params):
    """The die as it will be built: no stand-in. Only what is said about the files of this level counts."""
    p = subprocess.run(["verilator", "--lint-only", "--assert", "--timing", *WARN, "-Wno-fatal", "-Wno-TIMESCALEMOD", "--unroll-count", "48",
                        "--top-module", "hbf_base_die",
                        *(f"-G{k}={v}" for k, v in params.items()), f"+incdir+{AOU / 'AXI4MUX_3X1'}", f"+incdir+{AOU / 'LIB/ASYNC_APB_BRIDGE'}",
                        *map(str, [HERE / "lint.vlt", *link_core(), *ADAPTER, ROOT / "rtl/ram_1r1w.sv", *flash_channel(), *MINE])], capture_output=True,
                        text=True)
    said = re.findall(r"^%(?:Warning|Error).*", p.stderr, re.M)
    mine = [s for s in said if any(f.name in s for f in MINE) or s.startswith("%Error")]
    print("\n".join(mine))
    print(f"lint: {len(mine)} messages about the die level or errors, {len(said) - len(mine)} warnings about other files")
    return len(mine)


def tests_of(modules):
    """Name of every test -> its module."""
    return {t: m for m in modules for t in re.findall(r"@cocotb\.test\(.*?\)\nasync def (\w+)", (HERE / f"{m}.py").read_text())}


def digest(files):
    """Of what the tools see: a change of comments or of spaces at the end of a line does not make a result old."""
    h = hashlib.sha256()
    for f in files:
        text = f.read_text()
        if f.suffix != ".py":
            text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
        h.update("\n".join(s for line in text.splitlines() if (s := line.rstrip())).encode() + b"\0")
    return h.hexdigest()[:8]


def digest_of_tests(kind):
    tests = [*MODULE[kind], "host"]
    if kind == "package":
        tests.append("test_die_whole")
    return digest([HERE / f"{m}.py" for m in tests])


def check():
    """Kept results that were made from other sources or with other tests than those of today. Those with another link need the same LINK."""
    kept = {n: (e["sources"], n.split("run.py ")[1].split()[0]) for n, e in json.loads((OUT / "hbf_die_tests.json").read_text()).items()
            if (n.split()[0] == LABEL) == (LINK != ROOT)}
    old = [f"{name}: made from {was}, today {now}" for name, (was, kind) in kept.items()
           if was != (now := f"{digest(sources(kind))} with tests {digest_of_tests(kind)}")]
    print("\n".join(old) or f"all {len(kept)} kept results belong to the present files")
    return len(old)


def command(kind, params):
    """The name of a run in the results."""
    lclk = os.environ.get("LCLK", "1000")
    return " ".join([LABEL] * (LINK != ROOT) + ["AS_READ=1"] * AS_READ + [f"LCLK={lclk}"] * (lclk != "1000") + ["python tb/hbf_die/run.py", kind]
                    + [f"{k}={v}" for k, v in params.items()])


def keep(kind, params, verdicts, made_from):
    """One entry per command; a run of some tests only leaves the others of its entry as they were."""
    f = OUT / "hbf_die_tests.json"
    name = command(kind, params)
    OUT.mkdir(exist_ok=True)
    with open(f, "a+") as h:
        fcntl.flock(h, fcntl.LOCK_EX)
        h.seek(0)
        d = json.loads(h.read() or "{}")
        old = d.get(name, {})
        tests = old.get("tests", {}) if old.get("sources") == made_from else {}
        for t, v in verdicts.items():
            tests.setdefault(t, {}).update(v)
        d[name] = {"sources": made_from, "tests": tests}
        h.truncate(0)
        h.write(json.dumps(d, indent=1, sort_keys=True) + "\n")


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    if kind == "list":
        for k, m in MODULE.items():
            print(k, *tests_of(m))
        return 0
    if kind == "lint":
        return lint(params)
    if kind == "check":
        return check()
    top = TOP.get(kind, "tb_die")
    trace = os.environ.get("TRACE")
    way, swap = os.environ.get("WAY_PS"), os.environ.get("SWAP")
    build = BUILD / "_".join([kind] + [f"{k}{v}" for k, v in params.items()] + [LINK.name] * (LINK != ROOT) + ["as_read"] * AS_READ + [f"way{way}"] * bool(way)
                             + ["swap"] * bool(swap) + ["trace"] * bool(trace))
    build.mkdir(parents=True, exist_ok=True)
    lock = open(build / "lock", "w")            # a second run in the same folder waits
    fcntl.flock(lock, fcntl.LOCK_EX)
    r = get_runner("verilator")
    vlt = build / "public.vlt"                  # the tests touch only the ports of the bench
    vlt.write_text('`verilator_config\npublic_flat_rw -module "' + top + '" -var "*"\n')
    commands, jobs = r._build_command, os.environ.get("JOBS")
    hier = kind in HIER
    if hier:
        with open(vlt, "a") as f:
            f.writelines(f'hier_block -module "{b}"\n' for b in BLOCKS)

    speed = [f"OPT_FAST={os.environ.get('SIM_OPT', '-O2')}", "OPT_SLOW=-O0", "OPT_GLOBAL=-O1"]      # half of the text runs once only

    def build_commands():
        cmds = [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a for i, a in enumerate(c)] for c in commands()]
        if hier:                                # the blocks first, one after the other, then what holds them together
            cmds[1:1] = [[*cmds[1][:cmds[1].index("-f") + 1], "Vtop_hier.mk", "CFG_CXXFLAGS_COROUTINES=-fcoroutines", t] for t in ("Vtop.mk", "hier_build")]
        return [c + speed if c[0] == "make" else c for c in cmds]
    r._build_command = build_commands
    stamp = build / "sources"                   # what the program was made of, for the kept results
    if not os.environ.get("REUSE"):
        stamp.write_text(digest(sources(kind)))
        files = sources(kind)
        if AS_READ:
            assert kind == "func"
            boxes = [ADAPTER[0], ADAPTER[-1], ROOT / "rtl/link/hbf_link_dev.sv", ROOT / "rtl/hbf/hbf_boot_pkg.sv", ROOT / "rtl/hbf/hbf_channel.sv"]
            netlists = as_read.netlists([*PKG, *MINE], boxes, params, build / "read")
            files = [f for f in files if f.stem not in as_read.PARTS] + netlists
        if way:
            files = far(files, build, way)
        if swap:
            module, file = swap.split("=")
            files = [Path(file) if f.stem == module else f for f in files]
        r.build(sources=files, includes=[AOU / "AXI4MUX_3X1", AOU / "LIB/ASYNC_APB_BRIDGE"], hdl_toplevel=top, build_dir=build,
                parameters={k: int(v) for k, v in params.items()}, always=True, waves=bool(trace),
                defines={"HBF_CDC_RANDOM": 1, "ASSERTION_ON": 1, **({"HBF_STACK": 1} if hier else {}),
                         **({"HBF_PACKAGE": 1} if kind == "package" else {}), **({"AS_READ": 1} if AS_READ else {})},
                build_args=WARN + ["--timescale", "1ps/1ps", "--timing", "--no-sched-zero-delay", "--assert", "-O3", "--x-assign", "unique",
                                   "--x-initial", "unique",
                                   "--unroll-count", "48", "--output-split", "20000", *(["--trace-max-width", "128"] if trace else []),
                                   *(["--hierarchical", "-Wno-UNOPTFLAT", "-Wno-HIERBLOCK", "-Wno-HIERPARAM"] if hier else []),
                                   "-CFLAGS", "-fcoroutines"])
    if os.environ.get("BUILD_ONLY"):
        return 0
    OUT.mkdir(parents=True, exist_ok=True)      # some tests write their measurements there
    made_from = f"{stamp.read_text()} with tests {digest_of_tests(kind)}"
    other = os.environ.get("MODULE")
    kept = not (os.environ.get("PLUS") or other or way or swap)
    env = {"PYTHONPATH": f"{HERE}:{os.environ.get('PYTHONPATH', '')}", "RESULTS": str(OUT if kept else build), "WORK": str(build),
           "DIE_COMMAND": command(kind, params),
           "DIE_SOURCES": made_from, "DIE_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    names = tests_of(MODULE[kind])
    if os.environ.get("TESTCASE"):
        names = {n: other or names[n] for n in os.environ["TESTCASE"].split(",")}
    seeds = [int(s) for s in os.environ.get("SEED", "1").split("-")]
    verdicts, bad = {}, []
    for seed in range(seeds[0], seeds[-1] + 1):
        for n, module in names.items():         # each in its own process: an assertion ends only this one
            xml = build / f"{n}.xml"
            xml.unlink(missing_ok=True)
            try:
                r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, seed=seed,
                       extra_env={**env, "DIE_SEED": str(seed)},
                       plusargs=["+verilator+rand+reset+2", f"+verilator+seed+{seed}"] + os.environ.get("PLUS", "").split(),
                       test_filter=rf"\.{n}(/|$)", results_xml=str(xml),
                       waves=bool(trace), test_args=["--trace-file", str(build / f"{n}.vcd")] if trace else [])
                k, f = get_results(xml)
            except (SystemExit, RuntimeError):
                k, f = 1, 1
            ok = k and not f
            bad += [] if ok else [f"{n} (seed {seed})"]
            verdicts.setdefault(n, {})[f"seed {seed}"] = "passed" if ok else "failed"
            if bad and os.environ.get("STOP"):
                print(f"{kind}: failed: {bad[0]}")
                return 1
    if kept:
        keep(kind, params, verdicts, made_from)
    print(f"{kind}: {len(names)} tests, seeds {seeds[0]}..{seeds[-1]}, failed: {', '.join(bad) or 'none'}")
    return len(bad)


if __name__ == "__main__":
    sys.exit(main())
