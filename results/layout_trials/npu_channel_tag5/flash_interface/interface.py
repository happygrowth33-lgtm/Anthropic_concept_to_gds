"""Validate the routed flash LEF against the pin contract used by the channel."""
import argparse
from collections import Counter
from decimal import Decimal
import hashlib
import json
from pathlib import Path


def nm(s):
    value = Decimal(s) * 1000
    assert value == int(value), s
    return int(value)


def read(path):
    pin = layer = None
    size, pins, obs = None, {}, []
    for line in path.read_text().splitlines():
        w = line.strip().rstrip(";").split()
        if not w:
            continue
        if w[0] == "MACRO":
            assert w[1] == "npu_flash_end"
        elif w[0] == "SIZE":
            size = (nm(w[1]), nm(w[3]))
        elif w[0] == "PIN":
            pin = w[1]
            assert pin not in pins
            pins[pin] = {"boxes": []}
        elif w[0] in ("DIRECTION", "USE"):
            pins[pin][w[0]] = w[1]
        elif w[0] == "END" and len(w) > 1:
            pin = None
        elif w[0] == "LAYER":
            layer = w[1]
        elif w[0] == "RECT":
            b = (layer,) + tuple(map(nm, w[1:]))
            assert len(b) == 5 and b[1] < b[3] and b[2] < b[4]
            (obs if pin is None else pins[pin]["boxes"]).append(b)
        elif w[0] in ("POLYGON", "PATH", "VIA"):
            raise ValueError("Unsupported pin geometry: " + line)
    for pin, item in pins.items():
        assert {"boxes", "DIRECTION", "USE"} == set(item) and item["boxes"], pin
        item["boxes"].sort()
    return size, pins, obs


def audit(ref, new):
    old_size, before, _ = read(ref)
    size, after, obs = read(new)
    assert size == old_size == (649728, 1346544)
    assert before.keys() == after.keys() and len(after) == 6595
    supplies = {"VDD": "POWER", "VSS": "GROUND"}
    signals = sorted(after.keys() - supplies.keys())
    assert all(len(after[k]["boxes"]) == 1 for k in signals)
    wires = Counter(after[k]["boxes"][0][0] for k in signals)
    assert wires == {"M4": 176, "M5": 4364, "M7": 2053}
    for pin, use in supplies.items():
        assert after[pin]["USE"] == use and after[pin]["DIRECTION"] == "INOUT"
        assert all(row[0] == "M8" for row in after[pin]["boxes"])
    changed = [k for k in before if before[k] != after[k]]
    if changed:
        raise ValueError(f"{len(changed)} pins changed, sample {changed[0]}: "
                         f"{str(before[changed[0]])[:125]} -> {str(after[changed[0]])[:125]}")
    assert all((f"M{k}", 0, 0, *size) in obs for k in range(1, 9))
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    return dict(reference_sha256=digest(ref), routed_sha256=digest(new), size_nm=size,
                signals=len(signals), signal_metals=dict(sorted(wires.items())),
                supply_shapes={k: len(after[k]["boxes"]) for k in supplies},
                full_obstructions=[f"M{k}" for k in range(1, 9)],
                changed_pins=changed)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("reference", "routed", "result"):
        p.add_argument(key, type=Path)
    args = p.parse_args()
    report = audit(args.reference, args.routed)
    args.result.write_text(json.dumps(report, indent=2)+"\n")
    print(report)
