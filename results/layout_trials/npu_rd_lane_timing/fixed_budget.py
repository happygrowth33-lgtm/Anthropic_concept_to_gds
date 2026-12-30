"""Summarize identical-constraint timing separately from the raw finish reports."""
import hashlib
import json
import re
from pathlib import Path
import sys

out = Path(__file__).resolve().parent / "measured"


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def summarize(reference, trial):
    rc = json.loads((out / "rc.json").read_text())
    summary = {}
    norm = []
    for label, folder in (("reference", reference), ("trial", trial)):
        l = folder / "logs/asap7/npu_rd_lane/base"
        p = folder / "results/asap7/npu_rd_lane/base/6_final"
        sdc = p.with_suffix(".sdc").read_text()
        pattern = r"set_clock_latency ([0-9.]+) \[get_clocks \{io\}\]"
        latency, = re.findall(pattern, sdc)
        norm.append(re.sub(pattern, "", sdc))
        assert 'create_clock -name clk -period 1000.0000' in sdc
        assert 'create_clock -name io -period 1000.0000' in sdc
        meta = json.loads((l / "6_report.json").read_text())
        spef = sha(p.with_suffix(".spef"))
        assert spef == rc["original_sha256" if label == "reference" else "trial_sha256"]
        data = (out / ("tt-" + label + ".log")).read_text()
        assert "FIXED_TT_COMPLETE" in data and "[ERROR" not in data
        metrics = {}
        for kind, mode, worst, count in re.findall(r"^FIXED_TT (\w+) (\w+) ([-.0-9]+) (\d+)$", data, re.M):
            records = re.findall(rf"^NEAR {kind} {mode} ([-.0-9]+) (\S+) (\S+)$", data, re.M)
            violating = [x for x in records if float(x[0]) < 0]
            assert len(violating) == len(set(x[2] for x in violating)) == int(count)
            if float(worst) < 50:
                assert min(float(x[0]) for x in records) == float(worst)
            metrics[kind + "_" + mode] = dict(slack_ps=float(worst), negative_endpoints=int(count),
                                              worst_endpoint=violating[0][-1] if violating else None)
        assert set(metrics) == {k + "_" + t for k in ("reg", "in", "out") for t in ("max", "min")}
        slew = re.findall(r"^(\S+)\s+([.0-9]+)\s+([.0-9]+)\s+([-.0-9]+) \(VIOLATED\)$", data, re.M)
        assert len(slew) == meta["finish__timing__drv__max_slew"]
        assert meta["finish__timing__drv__max_cap"] == 0
        summary[label] = dict(job=folder.name, spef_sha256=spef, sdc_sha256=sha(p.with_suffix(".sdc")),
                              original_io_ps=float(latency), raw_setup_ps=meta['finish__timing__setup__ws'],
                              raw_hold_ps=meta['finish__timing__hold__ws'], fixed_tt=metrics,
                              slew_violations=len(slew), slew_pins={pin:float(s) for pin,_,_,s in slew})
    assert norm[0] == norm[1]
    assert summary['reference']['original_io_ps'] == 836.6
    assert summary['trial']['original_io_ps'] == 720
    summary['comparison'] = dict(period_ps=1000, io_latency_ps=836.6, single_sdc_difference="io latency",
                                 scope="Fixed TT I/O clock reference for both extracted designs. Project signoff re-centres the I/O clock independently at each corner.")
    (out / "fixed_budget.json").write_text(json.dumps(summary, indent=2) + "\n")
    for label in ("reference", "trial"):
        print(label, "slew", summary[label]["slew_violations"])
        for k, v in summary[label]["fixed_tt"].items():
            print(k, v["slack_ps"], v["negative_endpoints"], v["worst_endpoint"])


if __name__ == "__main__":
    summarize(*map(Path, sys.argv[1:]))
