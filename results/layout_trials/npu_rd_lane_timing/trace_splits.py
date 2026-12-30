"""Check the buffer splits against both OpenRCX extractions, in farads scaled to fF."""
import csv
import hashlib
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
out = root / "measured"
sys.path.insert(0, str(root.parent / "weight_stage_ctl_repair"))
from parasitics import read_spef


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main(original, trial):
    entries = [line.split()[1:] for line in (out / "filled-reopen.log").read_text().splitlines()
               if line.startswith("SPLIT ")]
    with (root / "changes.csv").open() as f:
        plan = {(x["change"], x["instance_or_sink"]) for x in csv.DictReader(f) if x["change"] != "size"}
    assert {(role, sink) for role, sink, *_ in entries} == plan
    stems = {x[-2] for x in entries}
    branches = {x[-1] for x in entries}
    assert len(plan) == len(entries) == len(branches) == len(stems) == len({x[2] for x in entries}) == 23
    assert not stems & branches
    old = read_spef(original, stems, "npu_rd_lane")
    new = read_spef(trial, stems | branches, "npu_rd_lane")
    rows = []
    for role, sink, buf, net, branch in entries:
        before, after, segment = old[net], new[net], new[branch]
        assert before["driver"] == after["driver"], net
        assert segment["driver"] == buf + "/Y" and segment["loads"] == {sink}, branch
        assert sink in before["loads"] and buf + "/A" not in before["loads"]
        assert after["loads"] == (before["loads"] - {sink}) | {buf + "/A"}, net
        c0, c1, c2 = (x["wire_fF"] for x in (before, after, segment))
        assert c0 > 0 and c1 >= 0 and c2 >= 0
        rows.append(dict(role=role, net=net, driver=before["driver"], original_sinks=len(before["loads"]),
                         sink=sink, buffer=buf, branch=branch, original_fF=c0, source_fF=c1, branch_fF=c2,
                         source_change_pct=round(100 * (c1 / c0 - 1), 3),
                         source_resistors=after["resistors"], branch_resistors=segment["resistors"]))
    summary = dict(original_sha256=digest(original), trial_sha256=digest(trial), splits=len(rows),
                   connected_original_networks=len(old), connected_trial_networks=len(new),
                   scope="SPEF D_NET values exclude pin capacitance. Resistance connectivity and wire "
                         "capacitance checks are independent of the timing and GDS checks.")
    for role, count in (("slew", 20), ("hold", 3)):
        group = [row for row in rows if row["role"] == role]
        assert len(group) == count
        c0, c1, c2 = [sum(r[key] for r in group) for key in ("original_fF", "source_fF", "branch_fF")]
        summary[role] = dict(count=count, source_wire_cap_lower=sum(r["source_fF"] < r["original_fF"] for r in group),
                             original_fF=round(c0, 6), source_fF=round(c1, 6), branch_fF=round(c2, 6),
                             source_change_pct=round(100 * (c1 / c0 - 1), 3),
                             both_segments_change_pct=round(100 * ((c1 + c2) / c0 - 1), 3))
    with (out / "rc.csv").open("w") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    (out / "rc.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
