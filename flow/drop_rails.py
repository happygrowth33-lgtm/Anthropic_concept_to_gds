"""Solve a large supply grid one rail at a time, keeping the voltage maps for repairs."""
import json
import os
from pathlib import Path
import subprocess
import sys


def combine(vdd, vss):
    positive, ground = vdd.copy(), vss.copy()
    supply = positive.pop("VDD")
    return_path = ground.pop("VSS")
    if positive != ground or "VSS" in positive or "VDD" in ground:
        raise ValueError("different operating points or unexpected rails in the voltage reports")
    return dict(positive, VDD=supply, VSS=return_path)


def measure(openroad, directory):
    report = directory / "drop.json"
    report.unlink(missing_ok=True)
    results = {}
    for rail in ("VSS", "VDD"):
        partial = directory / f"drop_{rail}.json"
        partial.unlink(missing_ok=True)
        subprocess.run([openroad, "-exit", "-no_init", "-no_splash", "/proj/flow/drop.tcl"],
                       env=dict(os.environ, DROP_RAIL=rail), check=True)
        results[rail] = json.loads(partial.read_text())
    data = combine(results["VDD"], results["VSS"])
    temporary = report.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=1) + "\n")
    temporary.replace(report)


if __name__ == "__main__":
    measure(sys.argv[1], Path("/work"))
