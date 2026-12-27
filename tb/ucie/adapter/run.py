#!/usr/bin/env python3
"""Build and run the tests of the die-to-die adapter with Verilator + cocotb.

  python tb/ucie/adapter/run.py func                      two adapters, behavioural PHY: function, errors, link management
  python tb/ucie/adapter/run.py package TX_LG=13         replay the two packet streams in PACKAGE_TRAFFIC, see tb/soc/die/README.md
  python tb/ucie/adapter/run.py rate RETRY_LG=6           speed over wire latency, latency -> results/ucie_adapter_rate_RETRY_LG6.json
  python tb/ucie/adapter/run.py plain NUM1=0              a partner without numbered flits: what plain UCIe can and cannot do
  python tb/ucie/adapter/run.py phy                       the same with the RTL of the logical PHY (rtl/ucie/ucie_logphy*.sv), down to the lanes
  python tb/ucie/adapter/run.py link                      the tests of tb/link/run.py func with this adapter below the protocol layer
  python tb/ucie/adapter/run.py link bw                   its bandwidth test -> results/ucie_adapter_link_bandwidth.json
  PHY=real python tb/ucie/adapter/run.py link [bw]        the same with the logical PHY instead of its behavioural model
  LINK_FROM=<repository> ... link [bw]                    protocol layer and its tests from there, if they are newer
  TESTCASE=<name>,... python tb/ucie/adapter/run.py ...   some tests only
  REUSE=1 ...                                             run what was built before
  SEED=<n> ...                                            other random numbers in func and plain
  python tb/ucie/adapter/run.py version                   check sums of today's RTL (without comments) and of today's tests

Which tests passed goes to results/ucie_adapter_tests.json, set by set (RESULTS=<folder>: elsewhere). Every result names the
check sums of the RTL and of the tests it was made with.
BUILD_ROOT, JOBS and SIM_OPT as in tb/run.py. `link` works on a copy of the sources in which only
tb/link/d2d_model.sv is exchanged for d2d_adapter.sv (same module name and ports); D2D_LG=<n> sets RETRY_LG there.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
BUILD = Path(os.environ.get("BUILD_ROOT", ROOT / "build"))
OUT = Path(os.environ.get("RESULTS", ROOT / "results"))
SETS = {"func": ("tb_ucie_adapter", "test_ucie_adapter", "test_review_adapter"), "rate": ("tb_ucie_adapter", "test_ucie_rate"),
        "package": ("tb_ucie_adapter", "test_package_link"),
        "plain": ("tb_ucie_adapter", "test_ucie_plain"), "phy": ("tb_ucie_adapter", "test_ucie_phy")}
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]
RTL = [ROOT / "rtl/ram_1r1w.sv"] + [ROOT / f"rtl/ucie/ucie_adapter{n}.sv" for n in ("_pkg", "_tx", "_rx", "_sb", "_lsm", "", "_wrap")]

BENCH = [HERE / f for f in ("rdi_model.sv", "link_rules.sv", "prot_model.sv", "tb_ucie_adapter.sv", "adapter_lib.py",
                            "adapter_ref.py", "test_ucie_adapter.py", "test_review_adapter.py", "test_ucie_rate.py", "test_ucie_plain.py", "test_package_link.py")]
MODEL = [HERE / "rdi_model.sv"]
UNDER_LINK = [HERE / f for f in ("link_rules.sv", "rdi_model.sv", "d2d_adapter.sv")]
# the RTL of the logical PHY with the lanes between two of them, behind the ports of rdi_model
REAL = [ROOT / f"rtl/ucie/ucie_{n}.sv" for n in ("phy_pkg", "logphy_tx", "logphy_rx", "logphy_align", "logphy_ltsm", "sideband_tx",
                                                 "sideband_rx", "logphy")] + [ROOT / "tb/ucie/lane_model.sv", ROOT / "tb/ucie/phy/rdi_phy.sv"]


def check_sum(files):
    """of the text; Verilog without comments and blanks"""
    text = "".join(re.sub(r"//[^\n]*|\s", "", f.read_text()) if f.suffix == ".sv" else f.read_text() for f in files)
    return hashlib.sha256(text.encode()).hexdigest()[:8]


def version():
    return {"rtl": check_sum(RTL), "bench": check_sum(BENCH)}


def stamp(folder, bench):
    """Notes from which Verilog sources the build in this folder was made; with REUSE=1 it has to be today's."""
    f, now = folder / "version.txt", check_sum(RTL + [b for b in bench if b.suffix == ".sv"])
    if os.environ.get("REUSE") != "1":
        f.write_text(now)
    elif not f.exists() or f.read_text() != now:
        sys.exit(f"the build in {folder} was made from other sources: run without REUSE=1")


def record(name, verdicts, **more_sums):
    """What passed and what failed; a run of some tests only leaves the others of its set as they were, if they had the same sources."""
    f = OUT / "ucie_adapter_tests.json"
    d = json.loads(f.read_text()) if f.exists() else {}
    sums, old = {**version(), **more_sums}, d.get(name, {}) if os.environ.get("TESTCASE") else {}
    kept = old["tests"] if {k: old.get(k) for k in sums} == sums else {}
    more = " ".join(f"{k}={os.environ[k]}" for k in ("PHY", "D2D_LG", "SEED") if os.environ.get(k))
    d[name] = {"command": f"{more} python tb/ucie/adapter/run.py {' '.join(sys.argv[1:])}".strip(), **sums, "tests": {**kept, **verdicts}}
    OUT.mkdir(exist_ok=True)
    f.write_text(json.dumps(d, indent=1) + "\n")


def tests_of(modules):
    """{name of the test: its module}"""
    return {t: m for m in modules for t in re.findall(r"@test\nasync def (\w+)", (HERE / f"{m}.py").read_text())}


def bench(kind, params):
    top, *modules = SETS[kind]
    if kind == "package":
        params.setdefault("TX_LG", "13")
    where = tests_of(modules)
    tag = "_".join([kind] + [f"{k}{v}" for k, v in params.items()])
    real = kind == "phy"
    build = BUILD / "_".join(["adapter"] + ["phy"] * real + [f"{k}{v}" for k, v in params.items()])    # func and rate share a bench
    build.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(exist_ok=True)
    r = get_runner("verilator")
    vlt = build / "public.vlt"                  # the tests touch only the ports of the bench
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{top}" -var "*"\n')
    commands, jobs = r._build_command, os.environ.get("JOBS")
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                                 for i, a in enumerate(c)] for c in commands()]
    if os.environ.get("REUSE") != "1":
        r.build(sources=[HERE / "lint.vlt"] + RTL + (REAL if real else MODEL) + [HERE / f for f in ("link_rules.sv", "prot_model.sv", f"{top}.sv")],
                hdl_toplevel=top, build_dir=build, parameters={k: int(v) for k, v in params.items()}, always=True,
                build_args=WARN + ["--timescale", "1ns/1ps", "--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique",
                                   "-CFLAGS", os.environ.get("SIM_OPT", "-O2")])
    stamp(build, BENCH)
    if os.environ.get("BUILD_ONLY") == "1":
        return 0
    work = build / kind
    work.mkdir(exist_ok=True)
    env = {"PYTHONPATH": str(HERE), "RESULTS": str(OUT), "TAG": f"ucie_adapter_{tag}", "WORK": str(work),
           "ADAPTER_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    names = os.environ["TESTCASE"].split(",") if os.environ.get("TESTCASE") else list(where)
    if not os.environ.get("TESTCASE"):
        (OUT / f"ucie_adapter_{tag}.json").unlink(missing_ok=True)      # every test adds its part
    total, bad, verdicts, seed = 0, [], {}, int(os.environ.get("SEED", "0"))
    extra = [f"+packets={Path(os.environ['PACKAGE_TRAFFIC']).resolve()}"] if kind == "package" else []
    for n in names:                             # each in its own process: an assertion ends only this one
        xml = work / f"{n}.xml"
        xml.unlink(missing_ok=True)
        try:
            r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=where[n], build_dir=build, extra_env=env,
                   plusargs=[*extra, f"+dir={work}", "+verilator+rand+reset+2", f"+verilator+seed+{1 + sum(map(ord, n)) + 10000 * seed}"],
                   test_filter=rf"\.{n}(/|$)", results_xml=str(xml))
            k, f = get_results(xml)
        except (SystemExit, RuntimeError):
            k, f = 1, 1
        total += k
        bad += [n] * bool(f or not k)
        verdicts[n] = "failed" if f or not k else "passed"
        record(tag + (f"_seed{seed}" if seed else ""), verdicts)        # at once: a run may be interrupted
    values = OUT / f"ucie_adapter_{tag}.json"
    if values.exists():
        values.write_text(json.dumps({**json.loads(values.read_text()), **version()}, indent=1) + "\n")
    print(f"ucie_adapter_{tag}: {len(names)} test functions, {total} tests, failed: {', '.join(bad) or 'none'}")
    return len(bad)


def link(args):
    """tb/link/run.py on a copy of the sources in which the model below the FDIs is this adapter."""
    kind = args[0] if args else "func"
    lg, real = os.environ.get("D2D_LG", "6"), os.environ.get("PHY") == "real"
    src, source = BUILD / "link_src", Path(os.environ.get("LINK_FROM", ROOT)).resolve()
    for sub in ("rtl/link", "tb/link"):
        shutil.copytree(source / sub, src / sub, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    sums = {sub.replace("/", "_"): check_sum(sorted(p for p in (source / sub).glob("*") if p.suffix in (".sv", ".py"))) for sub in ("rtl/link", "tb/link")}
    sums["bench"] = check_sum(UNDER_LINK)
    for f in ("rtl/hbf_rd_lane.sv", "rtl/hbf_rd_lane_ctl.sv", "rtl/hbf_rd_lane_dp.sv", "rtl/npu_ramfifo.sv", "rtl/ram_1r1w.sv", "tb/hbf_ch_model.sv"):
        shutil.copy2(ROOT / f, src / f)
    # CORE_FROM: a repository in which the link was built before, to compile the open core not once more
    core = (Path(os.environ.get("CORE_FROM", ROOT)) / "third_party").resolve()
    script = src / "tb/link/run.py"
    script.write_text(script.read_text().replace('AOU = ROOT / "third_party/', f'AOU = Path("{core}") / "'))
    has_ram = kind == "lanes" or 'own = [ROOT / "rtl/ram_1r1w.sv"]' in script.read_text()       # the runner there brings the RAM
    parts = [p for p in RTL if not (has_ram and p.name == "ram_1r1w.sv")] + [HERE / "link_rules.sv"] + (REAL if real else MODEL)
    top = (HERE / "d2d_adapter.sv").read_text().replace("RETRY_LG = 6", f"RETRY_LG = {lg}")
    if kind == "bw":
        top = top.replace("MORE     = 1", "MORE     = 0")   # comparable with the model: one kind of loss
    (src / "tb/link/d2d_model.sv").write_text("".join(p.read_text() for p in parts) + top)
    stamp(src, UNDER_LINK)
    out = src / "results"
    p = subprocess.Popen([sys.executable, "-B", str(script), kind, *args[1:]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         env={**os.environ, "BUILD_ROOT": str(BUILD), "RESULTS": str(out)})
    verdicts = {}
    for line in p.stdout:
        print(line, end="", flush=True)
        if m := re.search(r"\*\* test_link\w*\.(\S+)\s+(PASS|FAIL)\b", line):
            verdicts[m[1]] = {"PASS": "passed", "FAIL": "failed"}[m[2]]
    p.wait()
    if verdicts:
        record("_".join(["link", kind] + ["phy"] * real + [f"LG{lg}"] * (lg != "6")), verdicts, **sums)
    OUT.mkdir(exist_ok=True)
    for f in out.glob("*.json"):
        data = json.loads(f.read_text())
        data.update(version(), **sums)
        data["below_the_fdi"] = (f"two ucie_adapter with {1 << int(lg)} places in the retry buffer, "
                                 + ("two ucie_logphy and lane_model" if real else "behavioural PHY"))
        (OUT / f"ucie_adapter_{f.stem}{'' if lg == '6' else '_LG' + lg}{'_phy' * real}.json").write_text(json.dumps(data, indent=1) + "\n")
        f.unlink()
    return p.returncode


if __name__ == "__main__":
    kind, rest = sys.argv[1], sys.argv[2:]
    if kind == "version":
        sys.exit(print(version()))
    sys.exit(link(rest) if kind == "link" else bench(kind, dict(a.split("=") for a in rest)))
