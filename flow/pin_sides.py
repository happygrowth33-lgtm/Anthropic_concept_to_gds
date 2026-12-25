"""Do the pins of a finished macro stand where the plan wants them? Compares its LEF with flow/pins/<block>.txt (both formats:
"<side> <port> ..." of pins_by_side.tcl and "<side> <layer> <from> <to> <port> ..." of pins_window.tcl).

  python3 pin_sides.py <block> <macro.lef> <report.json>          exit code 1 when a pin is missing or in a wrong place

A block that places its pins with a script of its own has no such file: then the pins are only counted by side and layer.
"""
import collections
import fnmatch
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def read_lef(path):
    size, pins, pin, layer = None, {}, None, None
    for w in map(str.split, open(path)):
        if not w: continue
        if w[0] == "SIZE": size = float(w[1]), float(w[3])
        elif w[0] == "OBS": break
        elif w[0] == "PIN": pin, use = w[1].replace("\\", ""), None; pins[pin] = [None, []]
        elif w[0] == "USE" and pin: pins[pin][0] = w[1]
        elif w[0] == "LAYER": layer = w[1]
        elif w[0] == "RECT" and pin: pins[pin][1].append((layer, *map(float, w[-5:-1])))
    return size, {p: v for p, (use, v) in pins.items() if use not in ("POWER", "GROUND")}, {p: v for p, (use, v) in pins.items() if use in ("POWER", "GROUND")}


def side_of(size, r):
    """The edge a pin touches; in a corner the direction of its layer decides (odd metals run upwards)."""
    layer, a, b, c, d = r; up = int(layer[1:]) % 2; e = 0.002
    hit = [s for s, ok in (("top", d > size[1] - e), ("bottom", b < e), ("left", a < e), ("right", c > size[0] - e)) if ok]
    for s in hit:
        if (s in ("top", "bottom")) == bool(up): return s
    return hit[0] if hit else "inside"


def ports(what, bits):
    """Ports named by one word of the pin file: name, name[i], name[a:b], patterns, name{4}@2 (third quarter of the bits)."""
    m = re.fullmatch(r"(.*)\{(\d+)\}@(\d+)", what); of, part = (int(m[2]), int(m[3])) if m else (1, 0); what = m[1] if m else what
    m = re.fullmatch(r"([^\[]+)\[(\d+)(?::(\d+))?\]", what); idx = None
    if m: what = m[1]; a, b = int(m[2]), int(m[3] or m[2]); idx = range(a, b + 1) if a <= b else range(a, b - 1, -1)
    out = []
    for n in fnmatch.filter(bits, what):
        v = list(idx) if idx else bits[n]
        if of > 1: k = len(v) // of; v = v[part * k:(part + 1) * k]
        out += [n if i is None else f"{n}[{i}]" for i in v]
    return out


def main(block, lef, report):
    size, pins, power = read_lef(lef); place, count, wrong = {}, collections.Counter(), []
    for p, v in pins.items():
        if not v: wrong.append(f"{p}: no shape"); continue
        r = v[0]; s = side_of(size, r); place[p] = s, r[0], (r[1] + r[3]) / 2 if s in ("top", "bottom") else (r[2] + r[4]) / 2; count[f"{s} {r[0]}"] += 1
    bits = collections.defaultdict(list)
    for p in pins: m = re.fullmatch(r"(.*)\[(\d+)\]", p); bits[m[1] if m else p].append(int(m[2]) if m else None)
    for v in bits.values(): v.sort(key=lambda i: i or 0)
    path = f"{HERE}/pins/{block}.txt"; mk = f"{HERE}/{block}.mk"
    if os.path.exists(mk):
        m = re.search(r"^\s*export\s+PINS\s*[:?]?=\s*/proj/flow/(\S+)", open(mk).read(), re.M); path = f"{HERE}/{m[1]}" if m else path
    seen = collections.Counter()
    if os.path.exists(path):
        for line in open(path):
            w = line.split("#")[0].split()
            if not w: continue
            exact = len(w) > 4 and re.fullmatch(r"M\d", w[1]); layer, a, b = (w[1], *sorted(map(float, w[2:4]))) if exact else (None, 0, 0)
            for p in sum((ports(x, bits) for x in w[4 if exact else 1:]), []):
                seen[p] += 1
                if p not in place: wrong.append(f"{p}: not in the macro"); continue
                s, l, at = place[p]
                if s != w[0] or layer and (l != layer or not a - 0.1 <= at <= b + 0.1): wrong.append(f"{p}: {s} {l} {at:.3f}, wanted {w[0]}" + (f" {layer} {a:.3f}..{b:.3f}" if layer else ""))
        wrong += [f"{p}: not in the plan" for p in place if not seen[p]]
    out = dict(block=block, width_um=size[0], height_um=size[1], pins=len(pins), by_side=dict(sorted(count.items())), power={p: dict(collections.Counter(r[0] for r in v)) for p, v in power.items()},
               plan=os.path.basename(path) if os.path.exists(path) else None, wrong=len(wrong), examples=wrong[:12])
    json.dump(out, open(report, "w"), indent=1); print(json.dumps(out)); return not wrong


if __name__ == "__main__":
    sys.exit(0 if main(*sys.argv[1:]) else 1)
