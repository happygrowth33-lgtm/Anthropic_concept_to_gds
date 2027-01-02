#!/usr/bin/env python3
"""Tests of the controller without packet interface with the repository's own bench (tb/soc/ctl/run.py frame PKT=0).

  python fpga/kv260_glm/tb/patches/ctl.py        three builds: the original; the patched copy with the files of lists/ctl.f only; the same with FPGA_CLOCK_GATE,
                                                 where the clock gate of the Ibex is the buffer BUFGCE (a model of it here, bufgce.sv)

All three must pass the same tests, and every test must take the same simulated time."""
from tree import HERE, finish, prep, run, tests, tree, workdir

work, seen = workdir("ctl"), {}
for name in ("original", "patched", "bufgce"):
    at = tree(work / name, name != "original", bench=False)
    if name != "original":
        lines = (prep.LISTS / "ctl.f").read_text()
        if name == "bufgce":
            (at / "fpga_gate.sv").write_text("`define FPGA_CLOCK_GATE\n" + (HERE / "bufgce.sv").read_text())
            lines = "fpga_gate.sv\n" + lines
        (at / "rtl/soc/ctl.f").write_text(lines)
    rc = run(at, ["tb/soc/ctl/run.py", "frame", "PKT=0"], work / f"{name}.log", BUILD_ROOT=at / "build", RESULTS_DIR=at / "results")
    seen[name] = tests(at / "build/ctl_PKT0/frame.xml")
    print(f"{name}: exit code {rc}, {sum(s == 'passed' for s, _ in seen[name].values())} of {len(seen[name])} passed, "
          f"{sum(t for _, t in seen[name].values()) / 1000:,.0f} us simulated", flush=True)
a = seen["original"]
bad = [f"{t}: {a[t]} on the original, {seen[n].get(t)} on {n}" for n in ("patched", "bufgce") for t in a if a[t] != seen[n].get(t)]
bad += [f"{t} fails on the original" for t in a if a[t][0] != "passed"] + ([] if a else ["no test ran"])
finish(bad, work)
