#!/usr/bin/env python3
"""Build and run one test configuration of the HBF link with Verilator + cocotb.

  python tb/link/run.py func                     functional tests, NPU end against base-die end
  python tb/link/run.py bw                       bandwidth, latency, use of the flits -> results/link_bandwidth.json
  python tb/link/run.py bw RX_R=480              the same with other buffers -> results/link_bandwidth_RX_R480.json
  python tb/link/run.py lanes                    four hbf_rd_lane and the HBF channel model at its ends -> results/link_lanes.json
  TESTCASE=<name>,... python tb/link/run.py func some tests only

  REUSE=1 python tb/link/run.py func             run what was built before
  python tb/link/run.py model                    against a model of the NPU's end (host_model.sv) instead of the open core: more
                                                 kinds of flits than the open core sends, another profile
  python tb/link/run.py func HOST=model          any other set with this model: built in a minute, but without the registers of
                                                 the NPU's end (HOST=model may also stand in the environment)

BUILD_ROOT, JOBS and SIM_OPT as in tb/run.py. AOU_ASSERT=0 leaves out the checks inside the open core. PLUSARGS go to the
simulation.
The core becomes 50 MB of C++, ten minutes for one processor; only files that changed are compiled again.
"""
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
AOU = ROOT / "third_party/tt-oca-harness-aou/RTL"
SETS = {  # bench, tests, result file
    "func": ("tb_link", "test_link", "link_func"),
    "model": ("tb_link", "test_link_model", "link_model"),
    "bw": ("tb_link", "test_link_bw", "link_bandwidth"),
    "lanes": ("tb_link_lanes", "test_link_lanes", "link_lanes")}
PARAMS = dict(a.split("=") for a in sys.argv[2:] if "=" in a)
MODEL = PARAMS.pop("HOST", os.environ.get("HOST")) == "model" or sys.argv[1] == "model"
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]


def sources(top):
    """The open core in the order of its own file list, then ours, then the bench."""
    aou = [AOU / "packet_def_pkg.sv"] + sorted(p for p in AOU.rglob("*.*v") if p.name != "packet_def_pkg.sv")
    own = [ROOT / "rtl/ram_1r1w.sv"] + sorted((ROOT / "rtl/link").glob("hbf_*.sv"))       # npu_* is the compute die's end, tested in tb/npu
    if MODEL:                                   # only what hbf_link_dev uses of the open core
        aou = [p for p in aou if p.stem in ("packet_def_pkg", "AOU_FDI_BRINGUP_CTRL", "AOU_TX_FDI_IF", "AOU_ACTIVATION_CTRL", "AOU_CORE_SFR", "AOU_SYNC_FIFO_NS1M")]
        own = [p for p in own if p.stem not in ("hbf_link_host", "hbf_link_core")] + [HERE / "host_model.sv"]
    lanes = [ROOT / f"rtl/{f}.sv" for f in ("hbf_rd_lane", "hbf_rd_lane_ctl", "hbf_rd_lane_dp", "npu_ramfifo")] + [ROOT / "tb/hbf_ch_model.sv"] if top == "tb_link_lanes" else []
    return aou + own + lanes + [HERE / "d2d_model.sv", HERE / f"{top}.sv"]


def ports(top):
    """Names in the port list of the bench."""
    text = re.sub(r"//.*", "", (HERE / f"{top}.sv").read_text())
    head = text[text.index(") (") + 3: text.index(");")]
    head = re.sub(r"\[[^]]*\]|\b(input|output|wire|logic)\b", "", head)
    return re.findall(r"\w+", head)


def keep_times(build):
    """Verilator writes every file anew. Give those with the old content their old time back, so that make skips them."""
    book = build / "times.json"
    old = json.loads(book.read_text()) if book.exists() else {}
    new = {}
    for f in sorted(p for p in build.iterdir() if p.suffix in (".cpp", ".h", ".fast", ".slow")):
        digest = hashlib.sha256(f.read_bytes()).hexdigest()
        if old.get(f.name, [""])[0] == digest:
            os.utime(f, ns=(old[f.name][1], old[f.name][1]))
        new[f.name] = [digest, f.stat().st_mtime_ns]
    book.write_text(json.dumps(new))


def main():
    if sys.argv[1] == "--keep-times":
        return keep_times(Path(sys.argv[2]))
    kind, params = sys.argv[1], PARAMS
    top, module, tag = SETS[kind]
    tag = "_".join([tag] + [f"{k}{v}" for k, v in params.items()])
    name = os.environ.get("NAME")
    result = f"{tag}_{name}" if name else tag
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "_".join(["link", top] + ["model"] * MODEL + [f"{k}{v}" for k, v in params.items()])
    out = Path(os.environ.get("RESULTS", ROOT / "results"))
    out.mkdir(exist_ok=True)
    default = build.parent / "_".join(["link", top] + ["model"] * MODEL)
    if params and not build.exists() and (default / "times.json").exists():
        shutil.copytree(default, build)         # most of the core does not depend on the parameters
    build.mkdir(parents=True, exist_ok=True)
    r = get_runner("verilator")
    vlt = build / "public.vlt"                  # only the ports of the bench: a public signal costs an evaluation of all behind it
    vlt.write_text("`verilator_config\n" + "".join(f'public_flat_rw -module "{top}" -var "{v}"\n' for v in ports(top)))
    commands = r._build_command
    jobs = os.environ.get("JOBS")
    opt = [f"OPT_FAST={os.environ.get('SIM_OPT', '-O2')}", "OPT_SLOW=-O0", "OPT_GLOBAL=-O1"]

    def build_command():
        out = []
        for c in commands():
            c = [str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a for i, a in enumerate(c)]
            out += [[sys.executable, __file__, "--keep-times", str(build)], c + opt] if c[0] == "make" else [c]
        return out
    r._build_command = build_command
    defines = {} if os.environ.get("AOU_ASSERT") == "0" else {"ASSERTION_ON": 1}
    if os.environ.get("REUSE") != "1":
        r.build(sources=[HERE / "lint.vlt"] + sources(top), hdl_toplevel=top, build_dir=build, always=True, defines=defines,
                parameters={k: int(v) for k, v in params.items()}, includes=[AOU / "AXI4MUX_3X1", AOU / "LIB/ASYNC_APB_BRIDGE"],
                build_args=WARN + ["--timescale", "1ns/1ps", "--assert", "-O3",
                                   "--unroll-count", "48", "--output-split", "5000", "--output-split-cfuncs", "500"])
    if os.environ.get("BUILD_ONLY") == "1":
        return
    work = build / (name or "run")              # request files and logs
    work.mkdir(exist_ok=True)
    env = {"HOST": "model" if MODEL else "core", "PYTHONPATH": str(HERE), "RESULTS": str(out), "TAG": result, "WORK": str(work),
           "LINK_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    names = re.findall(r"@cocotb\.test\(.*\)\n(?:@.*\n)*async def (\w+)", (HERE / f"{module}.py").read_text())
    if os.environ.get("TESTCASE"):
        names = os.environ["TESTCASE"].split(",")
    else:
        (out / f"{result}.json").unlink(missing_ok=True)
    # cocotb 2.1 runs even a skipped test when selected by name. Session restart
    # writes both ends' CSRs, which only the real host implements.
    if MODEL and module == "test_link" and "second_session" in names:
        if os.environ.get("TESTCASE"):
            sys.exit("second_session needs both sets of registers. Use HOST=core.")
        names.remove("second_session")
    total, bad = 0, []
    for n in names:                             # each in its own process, so none runs long
        xml = work / f"{n}.xml"
        xml.unlink(missing_ok=True)
        try:
            r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, extra_env=env,
                   plusargs=[f"+dir={work}"] + os.environ.get("PLUSARGS", "").split(), test_filter=rf"\.{n}(/|$)", results_xml=str(xml))
            k, f = get_results(xml)
        except (SystemExit, RuntimeError):      # an assertion of the bench or the core ended the simulation
            k, f = 1, 1
        total += k
        bad += [n] * bool(f or not k)
    print(f"{result}: {len(names)} test functions, {total} tests, failed: {', '.join(bad) or 'none'}")
    sys.exit(len(bad))


main()
