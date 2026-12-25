#!/usr/bin/env python3
"""Build and run one test configuration of the logical PHY with Verilator + cocotb.

  python tb/ucie/phy/run.py tx            transmitter against the reference: lane map, scrambler, repair
  python tb/ucie/phy/run.py rx            receiver and its searches on lanes made in Python
  python tb/ucie/phy/run.py sb            both halves of the sideband
  python tb/ucie/phy/run.py train         two PHYs: bring-up, repair, retrain, errors on the sideband
  python tb/ucie/phy/run.py data          two PHYs: flits, errors, wandering clocks, a lane that breaks
  python tb/ucie/phy/run.py perf          two PHYs: latency, bandwidth, times -> results/ucie_phy_perf.json
  python tb/ucie/phy/run.py train SKEW=12 the same with other parameters
  TESTCASE=<name>,... some tests only     REUSE=1 run what was built before     SEED=<number> other random values,
                                          see also seeds.py

Verdicts and what the tests have measured go to results/ucie_phy_<set>[_PARAM][_SEED].json (RESULTS=<folder>: elsewhere).

BUILD_ROOT, JOBS and SIM_OPT as in tb/run.py. The front end and the wires are the model tb/ucie/lane_model.sv.
"""
import json
import os
import re
import sys
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
RTL = ROOT / "rtl/ucie"
SETS = {  # bench, tests, result file
    "tx": ("tb_ucie_tx", "test_ucie_tx", "ucie_phy_tx"),
    "rx": ("tb_ucie_rx", "test_ucie_rx", "ucie_phy_rx"),
    "sb": ("tb_ucie_sb", "test_ucie_sb", "ucie_phy_sb"),
    "train": ("tb_ucie_pair", "test_ucie_train", "ucie_phy_train"),
    "data": ("tb_ucie_pair", "test_ucie_data", "ucie_phy_data"),
    "perf": ("tb_ucie_pair", "test_ucie_perf", "ucie_phy_perf")}
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]


def sources(top):
    pkg = RTL / "ucie_phy_pkg.sv"
    rtl = {"tb_ucie_tx": ["ucie_logphy_tx.sv"], "tb_ucie_rx": ["ucie_logphy_rx.sv", "ucie_logphy_align.sv"],
           "tb_ucie_sb": ["ucie_sideband_tx.sv", "ucie_sideband_rx.sv"]}.get(top)
    if rtl is None:
        rtl = [f.name for pat in ("ucie_logphy*.sv", "ucie_sideband*.sv") for f in sorted(RTL.glob(pat)) if f.name != "ucie_logphy_syn.sv"]
    model = [HERE.parent / "lane_model.sv"] if top == "tb_ucie_pair" else []
    return [pkg] + [RTL / f for f in rtl] + model + [HERE / f"{top}.sv"]


def ports(top):
    """Names in the port list of the bench: only these are visible to Python."""
    text = re.sub(r"//.*", "", (HERE / f"{top}.sv").read_text())
    text = text[text.index(f"module {top}"):]
    head = text[re.search(r"\(\s*(?=input)", text).end(): text.index(");")]
    return re.findall(r"\w+", re.sub(r"\[[^]]*\]|\b(input|output|wire|logic)\b", "", head))


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    top, module, tag = SETS[kind]
    tail = [f"{k}{v}" for k, v in params.items()]
    seed = os.environ.get("SEED", "1")
    tag = "_".join([tag] + tail + [f"SEED{seed}"] * (seed != "1"))
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "_".join([top.removeprefix("tb_")] + tail)
    build.mkdir(parents=True, exist_ok=True)
    out = Path(os.environ.get("RESULTS", ROOT / "results"))
    out.mkdir(exist_ok=True)
    r = get_runner("verilator")
    vlt = build / "public.vlt"
    vlt.write_text("`verilator_config\nlint_off -rule SYNCASYNCNET -file \"*/tb/ucie/*\"\n"
                   + "".join(f'public_flat_rw -module "{top}" -var "{v}"\n' for v in ports(top)))
    commands = r._build_command
    jobs = os.environ.get("JOBS")
    opt = [f"OPT_FAST={os.environ.get('SIM_OPT', '-O2')}", "OPT_SLOW=-O0", "OPT_GLOBAL=-O1"]
    r._build_command = lambda: [[str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a
                                 for i, a in enumerate(c)] + (opt if c[0] == "make" else []) for c in commands()]
    if os.environ.get("REUSE") != "1":
        # registers without reset start with random contents, as on silicon
        r.build(sources=sources(top), hdl_toplevel=top, build_dir=build, parameters={k: int(v) for k, v in params.items()},
                build_args=WARN + ["--timescale", "1ns/1ps", "--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique"],
                always=True)
    if os.environ.get("BUILD_ONLY") == "1":
        return
    env = {"PYTHONPATH": str(HERE), "RESULTS": str(out), "TAG": tag, "SEED": seed, "PHY_PARAMS": ",".join(f"{k}={v}" for k, v in params.items())}
    names = re.findall(r"@cocotb\.test\(.*\)\n(?:@.*\n)*async def (\w+)", (HERE / f"{module}.py").read_text())
    if os.environ.get("TESTCASE"):
        names = os.environ["TESTCASE"].split(",")
    record = out / f"{tag}.json"
    if not os.environ.get("TESTCASE"):
        record.unlink(missing_ok=True)
    total, bad, verdict = 0, [], {}
    for n in names:                             # each in its own process, so none runs long
        xml = build / f"{n}.xml"
        xml.unlink(missing_ok=True)
        try:
            r.test(hdl_toplevel=top, hdl_toplevel_lang="verilog", test_module=module, build_dir=build, extra_env=env, seed=seed,
                   plusargs=["+verilator+rand+reset+2", f"+verilator+seed+{int(seed) + 1}"], test_filter=rf"\.{n}(/|$)", results_xml=str(xml))
            k, f = get_results(xml)
        except (SystemExit, RuntimeError):      # an assertion of the bench ended the simulation
            k, f = 1, 1
        total += k
        bad += [n] * bool(f or not k)
        verdict[n] = "failed" if f or not k else "passed"
    d = json.loads(record.read_text()) if record.exists() else {}
    d = {"command": " ".join(["python tb/ucie/phy/run.py", *sys.argv[1:]]), "seed": int(seed),
         "note": "front end and wires are a model: tb/ucie/lane_model.sv, or lanes made in Python",
         "tests": d.get("tests", {}) | verdict, "measured": d.get("measured", {})}
    record.write_text(json.dumps(d, indent=1) + "\n")
    print(f"{tag}: {len(names)} test functions, {total} tests, failed: {', '.join(bad) or 'none'}")
    sys.exit(len(bad))


main()
