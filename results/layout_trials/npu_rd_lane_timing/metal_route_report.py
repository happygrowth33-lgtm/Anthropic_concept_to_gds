"""Verify the saved M7 route command, its inputs and the OpenROAD report.

From the repository root use metal_route_report.py <M7-odb-dir> <route-check-dir>.
The scratch directory holds the post-preparation file hashes (def.compare)
and the original input hashes (source.sha256), plus the signed-off exit marker
'ok' written by the runner after a zero exit status and the final checksum check.
"""
from collections import Counter
from pathlib import Path
import hashlib
import json
import re
import sys


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def manifest(path):
    rows = [s.split("  ", 1) for s in path.read_text().splitlines()]
    files = {Path(p).name: h for h, p in rows}
    if len(files) != len(rows) or any(not re.fullmatch(r"[0-9a-f]{64}", h) for h in files.values()):
        raise ValueError(f"Invalid manifest {path.name}")
    return files


def parse(log, drc):
    required = ["AREA_DBU 0 0 158976 1021248", "NPU_COMPONENTS 142467",
                "OPENDB_ROUTED 1", "PLACEMENT_CHECKED", "M7_CHECK_START",
                f"M7_CHECK_FINISHED bytes={len(drc)}"]
    records = log.splitlines()
    if any(records.count(r) != 1 for r in required) or not re.search(r"^finished 0 peak MiB ", log, re.M):
        raise ValueError("Missing or incomplete detailed route verification")
    if re.search(r"\[ERROR|stopping only this trial", log):
        raise ValueError("OpenROAD run interrupted or reported an error")
    full = "PREFILL_ONLY" not in log
    if not full and "PREFILL_ONLY removed=92087 cells=50380" not in records:
        raise ValueError("Unexpected change in filler count")
    components = int(re.search(r"^Number of components:\s+(\d+)$", log, re.M)[1])
    if components != (142467 if full else 50380):
        raise ValueError("Wrong number of instances in detailed route review")
    lengths = re.findall(r"^(M[2-7])\s+(\d+\.\d+)um\s+\d+%", log, re.M)
    if [m for m, _ in lengths] != [f"M{i}" for i in range(2, 8)]:
        raise ValueError("Missing or repeated wiring layer")
    wire = {m: float(value) for m, value in lengths}
    lines = drc.decode("utf-8").splitlines()
    errors = Counter(line.split(":", 1)[1].strip() for line in lines if line.startswith("violation type:"))
    if drc and (not errors or not lines[0].startswith("violation type:") or "" in errors):
        raise ValueError("Unexpected marker format")
    return dict(design_is_routed=True, check_placement=True, checked_placement_instances=142467,
                check_stage="merged" if full else "pre-fill (power/ground-only filler cells removed in memory)",
                checked_drt_instances=components, layer_um=wire, wirelength_um=round(sum(wire.values()), 2),
                route_drc=sum(errors.values()), violations_by_rule=dict(sorted(errors.items())),
                drc_sha256=hashlib.sha256(drc).hexdigest())


def main(merged, scratch):
    code = Path(__file__).resolve().parent
    out = code / "measured"
    if not (scratch / "ok").read_text().strip():
        raise ValueError("Runner did not finish")
    src, stripped = (manifest(scratch / s) for s in ("source.sha256", "def.compare"))
    for p in (merged / "6_final.odb", merged / "6_final.def", code / "metal_check_input.tcl", code / "metal_route_check.tcl"):
        if src[p.name] != sha(p):
            raise ValueError(f"{p.name} input hash mismatch")
    if src["6_final.def"] != stripped["6_final.def"] or src["6_final.def"] != json.loads((out / "metal.json").read_text())["trial_def"]:
        raise ValueError("DEF changed")
    if stripped["6_final.odb"] != sha(scratch / "6_final.odb"):
        raise ValueError("OpenDB changed")
    prepared = (scratch / "prepare.log").read_text()
    if "CLEARED_GUIDES 483233\nSTRIPPED_DB_WRITTEN" not in prepared or "finished 0 peak MiB" not in prepared:
        raise ValueError("OpenDB preparation failed")
    log = (scratch / "run.log").read_bytes()
    drc = (scratch / "route.drc").read_bytes()
    result = parse(log.decode(), drc)
    result.update(odb_sha256=src["6_final.odb"], checked_odb_sha256=stripped["6_final.odb"],
                  log_sha256=hashlib.sha256(log).hexdigest(), unchanged_def_sha256=src["6_final.def"],
                  route_script_sha256=src["metal_route_check.tcl"], guides_removed=483233)
    (out / "metal_route_check.log").write_bytes(log)
    (out / "metal_route_check.drc").write_bytes(drc)
    (out / "metal_route_check.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result["check_stage"], result["wirelength_um"], "um", result["route_drc"], "violations")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
