#!/usr/bin/env python3
"""The layouts that really exist, as one file for tools/floorplan_check.py: flow/plan/layouts.json.

  python3 flow/plan/read_layouts.py <folder of read_odb.tcl> [--logs <folder of timing questions>:...] [--net <strip.json>] [--repo <root>]

Read again when a block has a new run (the check says so); a run that only goes on from the clock tree to the end keeps outline, pins and places. One block is enough:
the others keep their rows. If its outline or pins have changed, the levels around it have to be read, too; the program says which. The folder holds list.txt
and out/<key>.txt, .masters. Before the routing the times of the three corners come from flow/signoff.sh asked on the database after the clock tree
(<run>.4_1_cts.<corner>.txt, wires estimated); of finished layouts they stand in results/layout_runs/<run>/signoff_<corner>.txt, where the check itself reads them.
With the netlist of the strip (lay/npu/joints.py net) every wire between two neighbours is followed from pin to pin."""
import argparse, collections, glob, json, os, re, sys
from pathlib import Path
EDGE, SAME = 0.002, 0.0045                      # um: a pin touches the edge; two pins stand on one track (places are rounded to 2 nm)
STEP = 2.0                                      # um: a larger jump between two bits begins a new row of pins
RAM = re.compile(r"(ram|sram|fakeram|rom)")
CORNERS = ("TT", "SS", "FF")
FLASH = {"ul_v_i": "l_v", "ul_d_i": "l_d", "um_i": "um", "dm_o": "lc"}      # ports of the strip and what the flash end calls them (rtl/npu/npu_channel.sv)


def side(w, h, layer, x0, y0, x1, y1):
    """Edge that a pin touches; in a corner the direction of its layer decides (odd metals run upwards)."""
    up = int(layer[1:]) % 2
    hit = [s for s, ok in (("top", y1 > h - EDGE), ("bottom", y0 < EDGE), ("left", x0 < EDGE), ("right", x1 > w - EDGE)) if ok]
    return next((s for s in hit if (s in ("top", "bottom")) == bool(up)), hit[0] if hit else "inside")


def dump(f):
    """(w, h), area line, inner blocks, pins: name -> (edge, layer, x, y)"""
    size, area, inside, pins = None, None, [], {}
    for l in open(f):
        t = l.split()
        if t[0] == "die": size = float(t[3]), float(t[4]); assert float(t[1]) == float(t[2]) == 0, f
        elif t[0] == "area": area = [float(t[1]), float(t[2]), int(t[4]), int(t[5])]
        elif t[0] == "M": inside.append([t[1].replace("\\", ""), t[2], *map(float, t[3:7]), t[7]])
        elif t[0] == "P": r = [float(x) for x in t[5:9]]; pins[t[1].replace("\\", "")] = side(*size, t[4], *r), t[4], (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
    return size, area, inside, pins


def view(f):
    """The same of a finished layout from its view in the repository (gds/views/<module>/<module>.lef): (w, h), pins"""
    size, pins, name = None, {}, None
    for l in open(f):
        t = l.split()
        if not t: continue
        if t[0] == "SIZE": size = float(t[1]), float(t[3])
        elif t[0] == "OBS": break
        elif t[0] == "PIN": name, layer, use = t[1], None, None
        elif name and t[0] == "USE": use = t[1]
        elif name and t[0] == "LAYER": layer = t[1]
        elif name and t[0] == "RECT" and name not in pins and use not in ("POWER", "GROUND"): r = [float(x) for x in t[-5:-1]]; pins[name] = side(*size, layer,
            *r), layer, (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        elif t[0] == "END" and t[1:] == [name]: name = None
    return size, pins


def masters(f):
    """Outlines of the inner blocks as this level contains them: name -> ((w, h), pins: name -> (layer, x, y))"""
    out, now = {}, None
    for l in open(f) if Path(f).exists() else ():
        t = l.split()
        if t[0] == "MASTER": now = out[t[1]] = ((float(t[2]), float(t[3])), {})
        elif t[0] == "P": now[1][t[1].replace("\\", "")] = t[2], float(t[3]), float(t[4])
    return out


def bit(name):
    m = re.fullmatch(r"(.*)\[(\d+)\]", name); return (m[1], int(m[2])) if m else (name, None)


def rows(pins, fine):
    """Pins in rows: port, first bit, last bit, edge, layer, from, to (um along the edge). fine: also cut at every eighth of a port, so that a window of the plan
    always holds whole rows; else one row per port, edge and layer."""
    port = collections.defaultdict(dict)
    for n, (s, l, x, y) in pins.items(): p, i = bit(n); port[p][i] = s, l, x if s in ("top", "bottom") else y
    out = []
    for p, bits in sorted(port.items()):
        if not fine:
            g = collections.defaultdict(list)
            for i, (s, l, at) in bits.items(): g[s, l].append((at, i))
            for (s, l), v in sorted(g.items()): out.append([p, min(i or 0 for _, i in v), max(i or 0 for _, i in v), s, l, round(min(v, key=lambda t: t[0])[0],
                3), round(max(v, key=lambda t: t[0])[0], 3), len(v)])
            continue
        now, cut = None, len(bits) // 8 if len(bits) % 8 == 0 else 0
        for i, (s, l, at) in sorted(bits.items(), key=lambda t: -1 if t[0] is None else t[0]):
            if now and i == now[2] + 1 and [s, l] == now[3:5] and abs(at - last) <= STEP and not (cut and i % cut == 0): now[2] = i; now[5] = min(now[5],
                at); now[6] = max(now[6], at); now[7] += 1
            else: now = [p, i or 0, i or 0, s, l, at, at, 1]; out.append(now)
            last = at
    return [[*r[:5], round(r[5], 3), round(r[6], 3), r[7]] for r in out]


def slack(o, logs, repo):
    """ps at 1,000 ps (registers) and with the 200 ps that a neighbour gets (pins), TT / SS / FF."""
    t = dict(o.get("sign") or {}); kind = "finished wires"; done = [repo / f"results/layout_runs/{o['run']}/signoff_{c}.txt" for c in CORNERS]
    files = [(c, f) for c, f in zip(CORNERS, done)] if o["stage"] in ("routed", "accepted") and all(f.exists() for f in done) else []
    if not files and not t:                      # a later folder wins: the same question with finished blocks inside
        kind = "wires estimated, before the routing"; files = [(c, f) for d in logs for c in CORNERS for f in sorted(glob.glob(f"{d}/{o['run']}.*.{c}.txt"))]
    for c, f in files:
        text = open(f).read()
        if "no_model_of" in text: continue       # an inner block has no times in this corner: its ways would be missing, the answer too good
        for m in re.finditer(rf"SIGNOFF \S+ \S+ {c} (\w+) (-?[\d.]+)\s*$", text, re.M): t[f"{m[1]}_{c}"] = float(m[2])
    g = {k: [t.get(f"{n}_{c}") for c in CORNERS] for k, n in (("setup_ps", "setup_reg_ps"), ("hold_ps", "hold_reg_wns_ps"),
        ("setup_pins_ps", "setup_pins_rule_ps"), ("setup_all_ps", "setup_wns_ps"), ("mhz", "fmax_mhz"))}
    g = {k: v for k, v in g.items() if any(x is not None for x in v)}
    return dict(wires=kind, **g) if g else None


def joints(net, places, data, own, flash):
    """Every wire of npu_strip that joins two blocks: do both pins stand on one track of one layer? Then a straight piece of metal joins them; within a layer no wire may bend."""
    m = json.load(open(net))["modules"]["npu_strip"]; nets, found, at = collections.defaultdict(list), collections.defaultdict(collections.Counter), {}
    for i, b, x0, y0, _, _, o in places: at[i] = b, x0, y0, o == "MX"
    same = {y: a for c in m["cells"].values() if c["type"] == "$buf" for y, a in zip(c["connections"]["Y"], c["connections"]["A"])}      # a second name of a wire, no cell
    for raw, c in m["cells"].items():
        i = raw.replace("\\", "").strip()
        if i not in at: continue
        b, x0, y0, turned = at[i]; (_, h), pins = data[b]
        for port, bits in c["connections"].items():
            for k, n in enumerate(bits):
                while n in same: n = same[n]
                if isinstance(n, str): continue                              # a constant
                name = port if len(bits) == 1 and port in pins else f"{port}[{k}]"; l, x, y = pins[name]
                nets[n].append((i, b, l, x0 + x, y0 + (h - y if turned else y)))
    for port, name in FLASH.items():                                         # above the strip: its own pins against those of the flash end, which stands at the same x
        for n, (l, x, y) in flash.items():
            p, k = bit(n)
            if p == name: nets[n] = [("npu_flash_end", "npu_flash_end", l, x, y), ("strip", "npu_strip", *own[f"{port}[{k}]"])]
    far = {}
    for n in nets.values():
        if len(n) != 2: continue
        a, b = sorted(n); k = f"{a[0]} | {b[0]}"; across = a[2] in ("M4", "M6"); off = abs(a[4] - b[4]) if across else abs(a[3] - b[3])
        kind = "change of layer" if a[2] != b[2] else "straight" if off < SAME else "beside each other"; found[k][kind] += 1
        if kind == "beside each other": far[k] = max(far.get(k, 0), round(off, 3))
    return [[k, c["straight"], c["beside each other"], far.get(k, 0), c["change of layer"]] for k, c in sorted(found.items())]


def closed(repo, m, w, h):
    """Highest metal layer that the outline of a block closes for wires of the level above (over more than half of its area)."""
    for f in (repo / f"lay/npu/outl/{m}/results/asap7/{m}/base/{m}.lef", repo / f"gds/views/{m}/{m}.lef"):
        if not f.exists(): continue
        area, layer, inside = collections.Counter(), None, False
        for l in open(f):
            q = l.split()
            if q[:1] == ["OBS"]: inside = True
            elif q[:1] == ["LAYER"]: layer = q[1]
            elif inside and q[:1] == ["RECT"]: x0, y0, x1, y1 = map(float, q[-5:-1]); area[layer] += (x1 - x0) * (y1 - y0)
        top = [int(l[1:]) for l, v in area.items() if re.fullmatch(r"M\d", l) and v > w * h / 2]; return max(top, default=0)


def main():
    a = argparse.ArgumentParser(); a.add_argument("dumps"); a.add_argument("--logs", default=""); a.add_argument("--net")
    a.add_argument("--repo", default=str(Path(__file__).resolve().parents[2]))
    a = a.parse_args(); D, R = Path(a.dumps), Path(a.repo); fine = {p.stem for p in (R / "flow/plan/pins").glob("*.txt")}
    stages = {o["key"]: o for o in json.loads((R / "tools/block_status/stages.json").read_text())}
    source = dict(l.split() for l in (D / "list.txt").read_text().splitlines() if l.strip()); got = {f.stem: dump(f) for f in sorted((D / "out").glob("*.txt"))}
    today = {stages[k]["module"]: k for k in got}; out = {}
    for k, (size, area, inside, pins) in got.items():
        o = stages[k]
        blocks = [[i, m, round(x0, 3), round(y0, 3), round(x1 - x0, 3), round(y1 - y0, 3), r] for i, m, x0, y0, x1, y1, r in inside if not RAM.match(m)]
        e = out[k] = dict(run=o["run"], module=o["module"], database=os.path.basename(source.get(k, "")) or None, w=size[0], h=size[1], cells=area[2],
            cells_um2=round(area[0], 1),
                          rams=len(inside) - len(blocks), rams_um2=round(sum((x1 - x0) * (y1 - y0) for _, m, x0, y0, x1, y1, _ in inside if RAM.match(m)), 1),
                          blocks_um2=round(sum(b[4] * b[5] for b in blocks), 1),
                          slack=slack(o, a.logs.split(":") if a.logs else [], R), pins_n=len(pins), pins=rows(pins, o["module"] in fine), inside=blocks)
        e["closed_to"] = closed(R, o["module"], *size)          # 7: metal 1 to 7
        old = {}
        for m, (s, p) in masters(D / "out" / f"{k}.masters").items():
            t = today.get(m)
            if not t: old[m] = dict(size=s, today=None); continue
            now = got[t]; q = {n: v[1:] for n, v in now[3].items()}; both = p.keys() & q.keys(); other = [n for n in both if p[n][0] != q[n][0]]
            off = [max(abs(p[n][1] - q[n][1]), abs(p[n][2] - q[n][2])) for n in both if p[n][0] == q[n][0]]; far = [x for x in off if x > SAME]
            old[m] = dict(size=s, today=now[0], pins=len(q), missing=len(p.keys() ^ q.keys()), other_layer=len(other), moved=len(far),
                moved_um=round(max(far, default=0), 3))
        if old: e["outlines"] = old
        if k == "npu_strip" and a.net:
            pin = lambda b: (got[today[b]][0], {n: v[1:] for n, v in got[today[b]][3].items()})
            for w, src in (("joints", {b: pin(b) for b in {b[1] for b in blocks}}),
                ("joints_then", masters(D / "out" / f"{k}.masters"))):      # with today's layouts; as the strip contains them
                e[w] = joints(a.net, blocks, src, {n: v[1:] for n, v in pins.items()}, pin("npu_flash_end")[1])
    for e in out.values():                      # a joined level closes what its blocks close over more than half of its area
        if e["closed_to"] is None and e["inside"]:
            q = [(out[today[b[1]]]["closed_to"] or 0, b[4] * b[5]) for b in e["inside"] if b[1] in today]
            e["closed_to"] = max((l for l in range(1, 10) if sum(s for t, s in q if t >= l) > e["w"] * e["h"] / 2), default=0)
    f = R / "flow/plan/layouts.json"; stored = json.loads(f.read_text()) if f.exists() else {}; kept = {k: v for k, v in stored.items() if k not in out and k in stages}
    new = {k: k not in stored or any(e[q] != stored[k][q] for q in ("w", "h", "pins")) for k, e in out.items()}                # another outline or other pins than before
    lack = {k for k, v in kept.items() if any(v["module"] in e.get("outlines", {}) for e in out.values())                     # inside a level that was read
        or any(new[n] and (e["module"] in v.get("outlines", {}) or (k, n) == ("npu_strip", "npu_flash_end")) for n, e in out.items())}      # around or beside a block that changed
    if lack: sys.exit(f"nothing written. These belong to what was read and have to be in the folder, too: {', '.join(sorted(lack))}")
    if "npu_strip" in out and not a.net: sys.exit("nothing written. The wires between the blocks of the strip need its netlist: --net")
    out = dict(sorted({**kept, **out}.items()))
    text = ",\n".join(f' "{k}": ' + json.dumps(v, separators=(",", ":")) for k, v in out.items())
    (R / "flow/plan/layouts.json").write_text("{\n" + text + "\n}\n")
    print(f"flow/plan/layouts.json: {len(out)} layouts, {sum(len(v['pins']) for v in out.values())} rows of pins, {len(text):,} bytes")


if __name__ == "__main__": main()
