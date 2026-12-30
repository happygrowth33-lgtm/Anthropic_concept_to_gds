"""Build a subset of the shortened layout for a fresh route and extraction.

The screening numbers come from the layout with every proposed move. Changes
in coupling and changed neighbours make a second extraction necessary.
"""
import csv
import json
import sys
from pathlib import Path
from shorten import load


def select(first, alternate, target):
    base = load(first / "grid/fix/plan.txt")
    trial = load(alternate / "fix/plan.txt")
    assert base.keys() == trial.keys()

    def measures(folder):
        with (folder / "paths.csv").open() as fp:
            rows = list(csv.DictReader(fp))
        assert len(rows) == len(base)
        return {row["net"]: row for row in rows}

    before, after = measures(first), measures(alternate)
    assert before.keys() == after.keys() == base.keys()
    selected = []
    for net, row in base.items():
        prev, new, alt = before[net], after[net], trial[net]
        assert prev["driver"] == new["driver"]
        if row == alt:
            continue
        assert row[:5] == alt[:5] and row[6] == alt[6] != 0
        for p, rc in ((row, prev), (alt, new)):
            assert [int(rc[k]) for k in ("lower_track_nm","via_x_nm","upper_track_nm")] == p[5:]
        if all(float(new[k]) < float(prev[k]) for k in ("new_r_ohm", "new_total_fF")):
            selected.append(net)
            base[net] = alt
    assert selected
    (target / "fix/plan.txt").write_text("".join(
        " ".join(map(str, [n, *row])) + "\n" for n, row in base.items()))
    (target / "selected.json").write_text(json.dumps(selected, indent=2)+"\n")
    print("SELECTED", len(selected))


if __name__ == "__main__":
    select(*map(Path,sys.argv[1:]))
