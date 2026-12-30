"""Measure single-bank ASAP7 OpenFinRAM macros and screen project LEFs.

The recorded evidence and the model use micrometres. The cell-area comparison
is conditional on this particular 2RW bitcell. No macro is substituted.
"""
import argparse
import collections
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "flow"))
import ram_macro

TRIALS = ROOT / "results/layout_trials"
PITCH = 0.108 * 0.594  # BOUNDARY (100,0), verified against both 8T macros


def size(lef):
    m = re.search(r"^\s*SIZE\s+([\d.]+)\s+BY\s+([\d.]+)\s*;", lef.read_text(), re.M)
    if not m:
        raise ValueError(f"LEF size missing from {lef}")
    return tuple(map(float, m.groups()))


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def measure(p, kind):
    """Partition nominal column regions, counting repeated GDS elements once per placement."""
    import gdstk

    lib = gdstk.read_gds(str(p))
    top, = lib.top_level()
    rows, bits = map(int, re.fullmatch(r"sram_x(\d+)x(\d+)x1", top.name).groups())
    depth = rows * 4
    dp = kind == "pr11"
    counts = collections.Counter()
    cells = {cell.name: cell for cell in lib.cells}

    def visit(cell, n=1):
        counts[cell.name] += n
        for ref in cell.references:
            visit(ref.cell, n * max(1, ref.repetition.size))

    visit(top)
    storage = ["sram_cell_8t", "sram_cell_8t_b"] if dp else ["sram_cell_6t_122"]
    assert sum(counts[n] for n in storage) == depth * bits, p
    io = [n for n in counts if n.startswith("iocol_sram_8t_")] if dp else ["iocolgrp_sram_6t122_v2"]
    cols = [n for n in counts if n.startswith("colgrp_x")]
    assert sum(counts[n] for n in io) == bits * (2 if dp else 1), p
    assert sum(counts[n] for n in cols) == bits, p

    def dims(name):
        box, = [poly for poly in cells[name].polygons if (poly.layer, poly.datatype) == (100, 0)]
        a, b = box.bounding_box()
        return tuple(round(y - x, 6) for x, y in zip(a, b))

    def area(names):
        return sum(counts[n] * math.prod(dims(n)) for n in names)

    for n in storage:
        assert dims(n) == (0.108, 0.594 if dp else 0.27), n
    lef = p.with_suffix(".lef")
    w, h = size(lef)
    aw, ah = ram_macro.size(depth, bits)
    group, peripheral, array = area(cols), area(io), area(storage)
    cw, ch = dims(cols[0])
    assert all(dims(n) == (cw, ch) for n in cols)
    extra = (w - cw) * h if not dp else 0.0
    residual = w * h - group - extra
    assert min(group - array - peripheral, residual, extra) >= -1.e-5
    return dict(version=kind, name=top.name, depth=depth, bits=bits, ports="2RW" if dp else "1RW",
                width=w, height=h, area=w*h, model_1r1w=aw*ah, ratio=w*h/(aw*ah),
                pitch_x=dims(storage[0])[0], pitch_y=dims(storage[0])[1],
                io_count=sum(counts[n] for n in io), io_w=dims(io[0])[0], io_h=dims(io[0])[1],
                column_w=cw, column_h=ch, storage=array, io=peripheral,
                column_other=group-array-peripheral, noncolumn=residual,
                envelope_extension=extra, sha256_gds=digest(p), sha256_lef=digest(lef))


def screen():
    """Keep the one-copy-per-block convention used by the workload measurements."""
    for block in json.loads((TRIALS / "sram_usage.json").read_text())["blocks"]:
        for m in block["macros"]:
            d, b, mask = re.fullmatch(r"ram2p_(\d+)x(\d+)(m?)", m["model"]).groups()
            d, b = int(d), int(b)
            w, h = m["width_um"], m["height_um"]
            lef = ROOT / block["folder"] / (m["model"] + ".lef")
            ref = ram_macro.size(d, b, bool(mask))
            assert size(lef) == ref, lef
            if m["trial_shape"]:
                trial = json.loads((TRIALS / block["run"] / (m["model"] + ".json")).read_text())
                assert list(ref) == trial["default_size_um"]
                assert [w, h] == trial["trial_size_um"]
            else:
                assert ref == (w, h)
            array = d*b*PITCH
            yield dict(block=block["block"], model=m["model"], depth=d, bits=b,
                       count=m["instances"], width=w, height=h, area=w*h, array_2rw=array,
                       left_after_cells=w*h-array, array_percent=100*array/(w*h),
                       smaller_than_2rw_cells=int(array > w*h))


def write_csv(path, rows):
    with path.open("w", newline="") as f:
        out = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        out.writeheader()
        for row in rows:
            out.writerow({k: round(v, 8) if isinstance(v, float) else v for k, v in row.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=TRIALS/"openfin_area")
    for kind in ("main", "ab6", "pr11"):
        parser.add_argument("--"+kind, type=Path, nargs="+", help="GDS paths, each beside its LEF")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    data = list(screen())
    total = sum(x["count"] for x in data)
    small = [x for x in data if x["smaller_than_2rw_cells"]]
    print("Macro count", total, "below 2RW cell floor", sum(x["count"] for x in small))
    write_csv(args.out/"screen.csv", data)
    cases = [measure(p,k) for k in ("main","ab6","pr11") for p in (getattr(args,k) or [])]
    if cases:
        write_csv(args.out/"measurements.csv", sorted(cases,key=lambda q:(q["version"],q["depth"],q["bits"])))


if __name__ == "__main__":
    main()
