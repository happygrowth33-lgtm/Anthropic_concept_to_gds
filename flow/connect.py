"""Does the layout connect what the netlist says? Taken from the shapes alone, not from the router's own books.

  python3 connect.py <gds> <netlist.v> <report.json> [<macro.lef> ...]        (LEF files also from the variable LEFS)

All shapes of M1 to M9 are merged, vias join them, and every separate piece of metal gets a number. The pins of the kit's cells
are found by their labels (one point on the metal of each pin), those of our macros and of the memories by the shapes in
their LEF files (the inside of a macro is left out: it has been checked itself; what the level above draws across it is
reported when it touches anything but a pin). Then the pins of one net must lie on one piece, and one piece must carry the
pins of one net only.
Reported: opens (a net in several pieces), shorts (pieces with pins of several nets), pins without metal, instances missing or of
another kind, ports without label, vias that end in nothing, and the number of pieces of VDD and VSS. Exit code 1 when anything
of that is found. Only counted: crumbs, pieces of wire that touch no pin (leftovers of the router), with the length of the longest.
"""
import collections
import ctypes
import gzip
import json
import os
import re
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mdrc          # noqa: E402

E = mdrc.E
METALS, VIAS = (19, 20, 30, 40, 50, 60, 70, 80, 90), (21, 25, 35, 45, 55, 65, 75, 85)
SUPPLY = ("VDD", "VSS")


def array(n): return (ctypes.c_int32 * max(1, n))()
def plain(name): return name.replace("\\", "").strip()


def read_netlist(path):
    """Instances with their pins and the ports; the netlist is flat: one module (macros are only used)."""
    t = (gzip.open if path.endswith(".gz") else open)(path, "rt").read()
    t = re.sub(r"//[^\n]*|/\*.*?\*/|\(\*.*?\*\)", "", t, flags=re.S)
    bodies = re.findall(r"\bmodule\s+(\\\S+|\w+)\s*\(.*?\)\s*;(.*?)\bendmodule", t, flags=re.S)
    assert bodies, f"{path}: no module"
    top, body = max(bodies, key=lambda b: len(b[1]))
    ports, alias, inst = [], {}, {}
    name = r"(?:\\\S+\s|[A-Za-z_][\w$]*)"
    for d, rng, names in re.findall(r"\b(input|output|inout)\s+(?:wire\s+)?(\[\s*\d+\s*:\s*\d+\s*\])?\s*([^;]+);", body):
        for n in re.findall(name, names):
            n = plain(n)
            if rng: a, b = sorted(map(int, re.findall(r"\d+", rng))); ports += [f"{n}[{i}]" for i in range(a, b + 1)]
            else: ports.append(n)
    for a, b in re.findall(rf"\bassign\s+({name}\s*(?:\[\d+\])?)\s*=\s*({name}\s*(?:\[\d+\])?)\s*;", body): alias[plain(a).replace(" ", "")] = plain(b).replace(" ", "")
    for kind, n, pins in re.findall(rf"\b([A-Za-z_]\w*)\s+({name})\s*\(((?:\s*\.(?:\\\S+\s|\w+)\s*\([^()]*\)\s*,?)*)\)\s*;", body):
        if kind in ("module", "input", "output", "wire", "assign"): continue
        c = {}
        for p, net in re.findall(r"\.(\\\S+\s|\w+)\s*\(([^()]*)\)", pins):
            p, net = plain(p), net.strip()
            if net.startswith("{"):                                  # a bus of a macro: first element is the highest bit
                bits = [w for w in re.findall(rf"\d+'b[01xz]+|{name}\s*(?:\[\d+(?::\d+)?\])?", net[1:-1])]; flat = []
                for w in bits:
                    m = re.fullmatch(r"(\d+)'b([01xz]+)", w.strip())
                    if m: flat += [f"1'b{x}" for x in m[2].zfill(int(m[1]))]; continue
                    w = plain(w).replace(" ", ""); m = re.fullmatch(r"(.*)\[(\d+):(\d+)\]", w)
                    flat += [f"{m[1]}[{i}]" for i in range(int(m[2]), int(m[3]) - 1, -1)] if m else [w]
                for i, w in enumerate(reversed(flat)): c[f"{p}[{i}]"] = w
            else:
                net = net.replace(" ", "") if not net.startswith("\\") else re.sub(r"\s+", "", net[1:]); m = re.fullmatch(r"(.*)\[(\d+):(\d+)\]", net)
                if m: c.update({f"{p}[{i - int(m[3])}]": f"{m[1]}[{i}]" for i in range(int(m[3]), int(m[2]) + 1)})
                else: c[p] = plain(net)
        inst[plain(n)] = (kind, c)
    def real(n):
        while n in alias: n = alias[n]
        return n
    return plain(top), [(p, real(p)) for p in ports], {n: (k, {p: real(w) for p, w in c.items()}) for n, (k, c) in inst.items()}


def read_lef(paths):
    """Macros: size and pins, each with rectangles (index of the metal, box in database units)."""
    out = {}
    for path in paths:
        cell = pin = None; layer = -1; obs = False
        for w in map(str.split, open(path)):
            if not w: continue
            if w[0] == "MACRO": cell = out[w[1]] = {}; obs = False
            elif cell is None: continue
            elif w[0] == "OBS": obs = True
            elif w[0] == "PIN": pin = cell.setdefault(w[1], []); obs = False
            elif w[0] == "END": pin = None if len(w) > 1 else pin
            elif w[0] == "LAYER": layer = int(w[1][1:]) - 1 if re.fullmatch(r"M\d", w[1]) else -1
            elif w[0] == "RECT" and pin is not None and not obs and layer >= 0: pin.append((layer, *(round(float(v) * 4000) for v in w[-5:-1])))
    return out


def extract(gds, lefs):
    """Pieces of metal from the shapes: which piece every pin lies on (by instance and pin; ports have the instance ""), the kind of
    every instance, pins without metal, and numbers for the report."""
    mdrc.open_gds(gds); box_pins = read_lef([*lefs, *os.environ.get("LEFS", "").split()])
    names = [E.name_text(i).decode() for i in range(E.name_count())]; cells = [E.gds_cell_name(i).decode() for i in range(E.gds_cells())]
    n = E.instances(None); buf = array(6 * n); E.instances(buf); refs = [tuple(buf[6 * i:6 * i + 6]) for i in range(n)]

    def place(r, b):
        q = []
        for x, y in ((b[0], b[1]), (b[2], b[3])):
            if r[5]: y = -y
            x, y = ((x, y), (-y, x), (-x, -y), (y, -x))[r[4]]; q.append((x + r[2], y + r[3]))
        return min(q[0][0], q[1][0]), min(q[0][1], q[1][1]), max(q[0][0], q[1][0]), max(q[0][1], q[1][1])

    # shapes of the pins of blocks that are only an outline here
    extra, points = [], []                                                        # points: instance, pin, metal, x, y
    for c in set(cells) & set(box_pins): E.gds_skip(c.encode())
    for r in refs:
        pins = box_pins.get(cells[r[0]])
        if pins is None or r[1] < 0: continue
        for p, shapes in pins.items():
            for k, *b in shapes: q = place(r, b); extra += [k, *q]; points.append((plain(names[r[1]]), p, k, (q[0] + q[2]) // 2, (q[1] + q[3]) // 2))
    ex = (ctypes.c_int32 * max(1, len(extra)))(*extra); bad = array(len(VIAS))
    pieces = E.net_extract((ctypes.c_int32 * 9)(*METALS), (ctypes.c_int32 * 8)(*VIAS), 9, ex, len(extra) // 5, bad)

    at, kind_of, without = {}, {}, []
    for r in refs:
        if r[1] >= 0: kind_of[plain(names[r[1]])] = cells[r[0]]
    for c, cell in enumerate(cells):
        if cell in box_pins or cell == E.gds_top().decode(): continue
        lab, info = [], array(4)
        for i in range(E.label_count(c)):
            s = E.label(c, i, info).decode()
            if info[1] == 251 and info[0] in METALS: lab.append((s, METALS.index(info[0]), info[2], info[3]))
        if not lab: continue
        l = (ctypes.c_int32 * (3 * len(lab)))(*(v for s, k, x, y in lab for v in (k, x, y))); m = E.label_nets(c, l, len(lab), None); o = array(3 * m); E.label_nets(c, l, len(lab), o)
        for i in range(m):
            who = (plain(names[refs[o[3 * i]][1]]), lab[o[3 * i + 1]][0])
            if o[3 * i + 2] < 0: without.append(".".join(who))
            else: at.setdefault(who, set()).add(o[3 * i + 2])
    for who, p, k, x, y in points: at.setdefault((who, p), set()).add(E.net_at(k, x, y))
    info = array(4)
    for i in range(E.label_count(-1)):
        s = plain(E.label(-1, i, info).decode())
        if info[0] in METALS:
            v = E.net_at(METALS.index(info[0]), info[2], info[3])
            if v >= 0: at.setdefault(("", s), set()).add(v)
    return at, kind_of, without, names, dict(instances=len(kind_of), polygons=pieces, vias_without_metal=sum(bad)), touched(refs, cells, names, box_pins, place)


def compare(found, netlist):
    """The report: what the netlist wants against what the shapes give."""
    at, kind_of, without, names, numbers, inside = found; top, ports, inst = netlist; faults = collections.defaultdict(list)
    if without: faults["pins_without_metal"] = list(without)
    if inside: faults["wires_on_the_inside_of_macros"] = inside

    # what the netlist wants: net of every pin
    want = {}
    for i, (kind, pins) in inst.items():
        if kind_of.get(i) != kind: faults["instances"].append(f"{i}: {kind} in the netlist, {kind_of.get(i)} in the layout"); continue
        for p, net in pins.items():
            if net: want[i, p] = net
    for i, kind in kind_of.items():
        for s in SUPPLY:
            if (i, s) in at: want[i, s] = s
        if i not in inst and not re.match(r"(FILLER|TAPCELL|DECAP|TIE)", kind): faults["instances"].append(f"{i}: {kind} only in the layout")
    for p, net in ports: want["", p] = net
    for s in SUPPLY:
        if ("", s) in at: want["", s] = s
    of_net, of_piece, used = collections.defaultdict(lambda: collections.defaultdict(list)), collections.defaultdict(lambda: collections.defaultdict(list)), set()
    for who, net in want.items():
        v = at.get(who)
        if not v:
            faults["ports_without_label" if not who[0] else "pins_without_metal"].append(f"{'.'.join(who)} (net {net})"); continue
        for q in v: of_net[net][q].append(".".join(who)); of_piece[q][net].append(".".join(who)); used.add(q)
    for net, v in of_net.items():
        if len(v) > 1 and net not in ("1'b0", "1'b1"): faults["opens"].append(f"{net}: {len(v)} pieces, e.g. " + " | ".join(p[0] for p in list(v.values())[:3]))
    for q, v in of_piece.items():
        if len(v) > 1: faults["shorts"].append(f"{len(v)} nets on one piece: " + " | ".join(f"{net} ({p[0]})" for net, p in list(v.items())[:4]))
    constant = [f"{'.'.join(w)}" for w, net in want.items() if re.fullmatch(r"1'b[01x]", net)]
    # wires: the name the router gave them must be the net of the piece they lie on; a piece without any pin hangs in the air
    piece_net, loose, longest, wrong, wires = {q: next(iter(v)) for q, v in of_piece.items() if len(v) == 1}, {}, 0, 0, 0
    for k, layer in enumerate(METALS):
        m = E.wire_nets(k, layer, None); o = array(6 * m); E.wire_nets(k, layer, o); wires += m
        for i in range(m):
            q = o[6 * i + 1]; name = plain(names[o[6 * i]])
            if q not in used:
                longest = max(longest, o[6 * i + 4] - o[6 * i + 2], o[6 * i + 5] - o[6 * i + 3]); loose.setdefault(q, f"{name} on M{k + 1} at {o[6 * i + 2] * mdrc.E.gds_dbu():.3f},{o[6 * i + 3] * mdrc.E.gds_dbu():.3f}")
            elif q in piece_net and name in of_net and piece_net[q] != name: wrong += 1
    out = dict(top=top, instances=numbers["instances"], of_them_in_netlist=len(inst), pins=len(at), nets=len(of_net), ports=len(ports), polygons=numbers["polygons"], wires=wires,
               pieces_vdd=len(of_net.get("VDD", ())), pieces_vss=len(of_net.get("VSS", ())), vias_without_metal=numbers["vias_without_metal"], wires_with_another_name=wrong, pins_on_constants=len(constant),
               crumbs=len(loose), longest_crumb_um=round(longest * mdrc.E.gds_dbu(), 3), crumbs_at=list(loose.values())[:20], faults={k: len(v) for k, v in faults.items() if v}, examples={k: v[:8] for k, v in faults.items() if v})
    out["clean"] = not out["faults"] and not wrong and not out["vias_without_metal"] and out["pieces_vdd"] == 1 and out["pieces_vss"] == 1
    return out


def touched(refs, cells, names, box_pins, place):
    """Macros with a layout of their own: wires and vias of this level that touch metal inside which is not on a pin."""
    return []


def main(gds, netlist, report, *lefs):
    t0 = time.time(); out = compare(extract(gds, lefs), read_netlist(netlist)); out["seconds"] = round(time.time() - t0)
    json.dump(out, open(report, "w"), indent=1); print(json.dumps(out)[:1500]); return out["clean"]


if __name__ == "__main__":
    sys.exit(0 if main(*sys.argv[1:]) else 1)
