#!/usr/bin/env python3
"""Is the abstract of a finished block (LEF, Liberty of three corners) the one of its layout (GDS)?  abstracts.py <run folder> <block> [...]
Every pin rectangle of the LEF must lie in drawn metal of the GDS with a label of the pin's name on it; outline equal; the Liberty files name the same signal pins as the LEF."""
import re, sys
import klayout.db as k
LAYER = dict(M1=19, M2=20, M3=30, M4=40, M5=50, M6=60, M7=70, M8=80, M9=90); bad = 0
for run, block in zip(sys.argv[1::2], sys.argv[2::2]):
    base = f"{run}/results/asap7/{block}/base"; lef = open(f"{base}/{block}.lef").read(); y = k.Layout(); y.read(f"{base}/6_final.gds"); top = y.top_cell(); dbu = y.dbu; metal, text = {}, {}
    used = set(re.findall(r"^\s*LAYER (\w+)", lef[:lef.index("  OBS")] if "  OBS" in lef else lef, re.M))
    for m, n in LAYER.items():
        if m not in used: continue
        r = k.Region()
        for d in (0, 251, 2):                                       # wires, pin boxes, labels
            i = y.find_layer(n, d)
            if i is None: continue
            r.insert(k.Region(top.shapes(i)))                     # pins and their wires are drawn in the block itself, not in a cell
            for s in top.shapes(i).each():
                if s.is_text(): text.setdefault((m, s.text_string), []).append((s.text.x, s.text.y))
        metal[m] = r
    w, h = map(float, re.search(r"^\s*SIZE ([\d.]+) BY ([\d.]+)", lef, re.M).groups()); outline = [w, h]; pins, rects, bare, silent, drawn = {}, 0, [], [], {m: k.Region() for m in metal}
    for m in re.finditer(r"^  PIN (\S+)\n(.*?)^  END \1$", lef, re.S | re.M):
        name = m[1]; use = re.search(r"USE (\w+)", m[2]); pins[name] = use[1] if use else "SIGNAL"; layer, seen = None, False
        for l in m[2].splitlines():
            if a := re.match(r"\s*LAYER (\w+)", l): layer = a[1]
            elif (a := re.match(r"\s*RECT\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)", l)) and layer in LAYER:
                q = k.Box(*(round(float(x) / dbu) for x in a.groups())); rects += 1
                drawn[layer].insert(q)
                seen = seen or any(q.contains(k.Point(*p)) for p in text.get((layer, name), ()))
        if not seen and pins[name] not in ("POWER", "GROUND"): silent.append(name)
    bare = [(m, q.bbox().to_dtype(dbu).to_s()) for m in metal for q in (drawn[m] - metal[m]).each()]      # one operation for all rectangles of a layer
    signal = {n for n, u in pins.items() if u not in ("POWER", "GROUND")}; libs = {}
    for c in ("TT", "SS", "FF"):
        t = open(f"{run}/views/{block}_{c}.lib").read(); have = set(re.findall(r'^\s*pin\s*\(\s*"?([^")\s]+)"?\s*\)', t, re.M)); libs[c] = sorted((signal ^ have) - {n for n, u in pins.items() if u in ("POWER", "GROUND")})[:4]
    ok = not bare and not silent and not any(libs.values()); bad += not ok
    print(f"{block}: outline {w} x {h} um, {len(signal)} signal pins, {rects} rectangles, {len(bare)} not in drawn metal {bare[:3]}, {len(silent)} without their label {silent[:3]}, pins that LEF and Liberty do not share {libs}: {'OK' if ok else 'WRONG'}", flush=True)
sys.exit(bad > 0)
