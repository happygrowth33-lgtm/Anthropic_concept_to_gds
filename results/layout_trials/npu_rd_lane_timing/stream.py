"""Cross-check routed DEF component transforms against the actual GDS stream."""
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

import klayout.db as db


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect(gds, routed, lef):
    src = Path(__file__).resolve().parent
    master = "ram2p_4096x128"
    assert "SIZE 143.856 BY 231.552" in lef.read_text()
    buf = {x[2]: x[3] for x in (line.split() for line in (src / "measured/filled-reopen.log").read_text().splitlines()) if x and x[0] == "SPLIT"}
    changes = {}
    with (src / "changes.csv").open() as f:
        for row in csv.DictReader(f):
            who = row["instance_or_sink"]
            if row["change"] != "size":
                who = buf[who]
            changes[who] = (row["new_master"], round(float(row["x_um"]) * 1000), round(float(row["y_um"]) * 1000))
    assert len(changes) == 47 and len(buf) == 23
    pattern = re.compile(r"\s*-\s+(\S+)\s+(\S+).*?\+ (?:FIXED|PLACED) \( (\d+) (\d+) \) (\S+) ;")
    expected = Counter()
    sites = {}
    memories = []
    with routed.open() as f:
        for line in f:
            if line.startswith("UNITS DISTANCE MICRONS"):
                assert line.split()[3] == "1000"
            if line.startswith("COMPONENTS "):
                total = int(line.split()[1])
                break
        for line in f:
            if line.startswith("END COMPONENTS"):
                break
            match = pattern.fullmatch(line.rstrip())
            assert match, line[:130]
            name, cell, x, y, orient = match.groups()
            assert orient in ("N", "FS", "FN", "S")
            x, y = int(x), int(y)
            if cell == master:
                assert orient == "N"
                memories.append([x, y])
            if name in changes:
                assert changes[name] == (cell, x, y), (name, changes[name], cell, x, y)
                sites[name] = (cell, x, y, orient)
            expected[cell, x, y, orient] += 1
    assert sum(expected.values()) == total and len(sites) == 47
    assert memories == [[7344, y] for y in (8640, 242784, 546912, 781920)]
    layout = db.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    assert top.name == "npu_rd_lane" and layout.dbu == 0.00025
    std = Path("/OpenROAD-flow-scripts/flow/platforms/asap7/lef/asap7sc7p5t_28_R_1x_220121a.lef")
    dims = {m: (round(1000 * float(w)), round(1000 * float(h))) for m, w, h in
            re.findall(r"^MACRO (\S+).*?^ +SIZE ([.0-9]+) BY ([.0-9]+) ", std.read_text(), re.M | re.S)}
    dims[master] = (143856, 231552)
    actual = Counter()
    vias = Counter()
    for inst in top.each_inst():
        m = inst.cell.name
        if m.startswith("VIA_"):
            vias[m] += inst.size()
            continue
        assert inst.size() == 1 and inst.trans.angle in (0, 2)
        x, y = inst.trans.disp.x, inst.trans.disp.y
        assert x % 4 == y % 4 == 0
        mirror = inst.trans.is_mirror()
        orient = {(0, False): "N", (0, True): "FS", (2, True): "FN", (2, False): "S"}[inst.trans.angle, mirror]
        w, h = dims[m]
        actual[m, x // 4 - (w if orient in ("FN", "S") else 0),
               y // 4 - (h if orient in ("FS", "S") else 0), orient] += 1
    print("Component counts", total, sum(actual.values()), "missing", (expected - actual).most_common(4), "extra", (actual - expected).most_common(4))
    assert all(actual[key] == 1 for key in sites.values())
    assert actual == expected
    macro = layout.cell(master)
    assert macro is not None
    print("Memory outline", macro.bbox(), "child references", macro.child_instances(), "empty", macro.is_empty())
    return dict(top=top.name, dbu_um=layout.dbu, gds_sha256=sha(gds), def_sha256=sha(routed),
                lef_sha256=sha(lef), standard_lef_sha256=sha(std), def_components=total, gds_components=sum(actual.values()), via_references=dict(vias),
                unmatched=0, cells_resized=len(changes)-len(buf), inserted_buffers=len(buf),
                memory_reference=master, memory_sites_nm=memories, memory_empty=macro.is_empty(),
                memory_children=macro.child_instances(), memory_bbox_dbu=str(macro.bbox()),
                scope="Cell type, position and orientation. Memory is an abstract macro. Connectivity, geometry checks and timing are separate.")


if __name__ == "__main__":
    summary = inspect(*map(Path, sys.argv[1:]))
    Path("lane_stream.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary)
