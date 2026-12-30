"""Does the layout connect what the netlist says? Taken from the shapes alone, not from the router's own books.

  python3 connect.py <gds> <netlist.v> <report.json> [<file.lef> ...]        (LEF files also from the variable LEFS)

All shapes of M1 to M9 are merged, vias join them, and every separate piece of metal gets a number. The pins of the kit's cells
are found by their labels (one point on the metal of each pin), those of our macros and of the memories by the shapes in
their LEF files (the inside of a macro is left out: it has been checked itself; what the level above draws across it is
reported when it touches anything but a pin). Then the pins of one net must lie on one piece, and one piece must carry the
pins of one net only.
A LEF file is only a promise of metal, so it is held against the shapes, twice: with the block's own LEF among the files, every
rectangle of every pin must be covered completely by drawn metal of the piece that is the net of that pin; and every rectangle
of every pin of a macro must be covered by the drawn metal of that macro as it lies in this very file. "layout" is a number for all
drawn shapes of a block: the level above holds the block that was checked when "macros" shows the same number (judge.py compares).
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
import resource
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
    del bodies, t
    ports, alias, inst = [], {}, {}
    name = r"(?:\\\S+\s|[A-Za-z_][\w$]*)"
    for d, rng, names in re.findall(r"\b(input|output|inout)\s+(?:wire\s+)?(\[\s*\d+\s*:\s*\d+\s*\])?\s*([^;]+);", body):
        for n in re.findall(name, names):
            n = plain(n)
            if rng: a, b = sorted(map(int, re.findall(r"\d+", rng))); ports += [f"{n}[{i}]" for i in range(a, b + 1)]
            else: ports.append(n)
    for a, b in re.findall(rf"\bassign\s+({name}\s*(?:\[\d+\])?)\s*=\s*({name}\s*(?:\[\d+\])?)\s*;", body): alias[plain(a).replace(" ", "")] = plain(b).replace(" ", "")
    for match in re.finditer(rf"\b([A-Za-z_]\w*)\s+({name})\s*\(((?:\s*\.(?:\\\S+\s|\w+)\s*\([^()]*\)\s*,?)*)\)\s*;", body):
        kind, n, pins = match.groups()
        if kind in ("module", "input", "output", "wire", "assign"): continue
        c = {}
        for p, net in re.findall(r"\.(\\\S+\s|\w+)\s*\(([^()]*)\)", pins):
            p, net = sys.intern(plain(p)), net.strip()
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
        inst[plain(n)] = (sys.intern(kind), c)
    def real(n):
        while n in alias: n = alias[n]
        return n
    for _, pins in inst.values():
        for p, w in pins.items():
            pins[p] = real(w)
    return plain(top), [(p, real(p)) for p in ports], inst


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
    mdrc.open_gds(gds); box_pins = read_lef([*lefs, *os.environ.get("LEFS", "").split()]); own = box_pins.pop(E.gds_top().decode(), None)
    names = [E.name_text(i).decode() for i in range(E.name_count())]; cells = [E.gds_cell_name(i).decode() for i in range(E.gds_cells())]
    # Read the six integers per reference directly from the native array.
    # A large top has hundreds of thousands of via references as well as cells.
    n = E.instances(None); buf = array(6 * n); E.instances(buf)
    refs = ((ctypes.c_int32 * 6) * n).from_buffer(buf)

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
    metals = (ctypes.c_int32 * 9)(*METALS); pieces = E.net_extract(metals, (ctypes.c_int32 * 8)(*VIAS), 9, ex, len(extra) // 5, bad)
    m = E.inside(metals, 9, ex, len(extra) // 5, None); o = array(6 * m); E.inside(metals, 9, ex, len(extra) // 5, o); u = E.gds_dbu()
    inside = [f"{plain(names[refs[o[6 * i]][1]])}: M{o[6 * i + 1] + 1} at {o[6 * i + 2] * u:.3f},{o[6 * i + 3] * u:.3f}" for i in range(m)]

    at, kind_of, without = {}, {}, []
    # Many labels, especially those on power rails, refer to the same piece.
    # Only share immutable singleton sets. A pin touching multiple pieces
    # must retain all of them for open detection.
    single = {}
    def add_label(who, piece):
        old = at.get(who)
        if old is None:
            if piece not in single: single[piece] = frozenset((piece,))
            at[who] = single[piece]
        elif piece not in old:
            at[who] = old | {piece}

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
            else: add_label(who, o[3 * i + 2])
    for who, p, k, x, y in points: add_label((who, p), E.net_at(k, x, y))
    info, bare = array(4), set()
    for i in range(E.label_count(-1)):
        s = plain(E.label(-1, i, info).decode())
        if info[0] in METALS:
            v = E.net_at(METALS.index(info[0]), info[2], info[3])
            if v >= 0: add_label(("", s), v)
            else: bare.add(s)
    single.clear()
    # the shapes of one pin of a macro are joined inside it; shapes of its supplies that this level does not reach are only counted
    on, up, numbers = collections.Counter(p for v in at.values() for p in v), {}, dict(instances=len(kind_of), polygons=pieces, vias_without_metal=sum(bad))
    def root(p):
        while p in up: p = up[p]
        return p
    wide = {(who, p) for who, p, *_ in points}; numbers["supply_shapes_of_macros"] = sum(len(at[w]) for w in wide if w[1] in SUPPLY)
    numbers["of_them_without_a_wire"] = sum(on[q] == 1 for w in wide if w[1] in SUPPLY for q in at[w])
    del on
    for w in wide:
        v = {root(p) for p in at[w]}; keep = min(v); up.update({p: keep for p in v if p != keep})
    if up:
        # No key changes. Keep a single copy of the pin-to-piece table.
        for w, v in at.items():
            if any(p in up for p in v):
                at[w] = {root(p) for p in v}
    numbers["up"], numbers["bare"] = up, bare

    # the promises of the LEF files against the drawn metal: macros as they lie in this file, and the block itself
    um = E.gds_dbu(); metal_list = (ctypes.c_int32 * 9)(*METALS); macros, uncovered = {}, []
    def cover(c, pins, who):
        flat = [(p, k, b) for p, v in pins.items() for k, *b in v]; area = (ctypes.c_int64 * max(1, len(flat)))()
        n = E.bare_pins(c, metal_list, 9, (ctypes.c_int32 * max(1, 5 * len(flat)))(*(x for _, k, b in flat for x in (k, *b))), len(flat), area)
        if n > 0: uncovered.extend(f"{who}{p}: M{k + 1} {(b[2] - b[0]) * um:.3f} x {(b[3] - b[1]) * um:.3f} um at {b[0] * um:.3f},{b[1] * um:.3f}, {100 * a / max(1, (b[2] - b[0]) * (b[3] - b[1])):.0f} % without metal" for (p, k, b), a in zip(flat, area) if a)
        return n, flat
    for c, cell in enumerate(cells):
        if cell not in box_pins: continue
        n, flat = cover(c, box_pins[cell], f"{cell}."); macros[cell] = dict(placed=sum(r[0] == c for r in refs), pins=len(flat), layout=f"{E.gds_mark(c):016x}" if n >= 0 else "outline only")
    numbers["macros"], numbers["layout"], numbers["uncovered"], numbers["elsewhere"], numbers["own_pins"] = macros, f"{E.gds_mark(-1):016x}", uncovered, [], 0
    if own is not None:
        flat = cover(cells.index(E.gds_top().decode()), own, "own pin ")[1]; numbers["own_pins"] = len(flat)
        for p, k, b in flat:
            q = E.net_at(k, (b[0] + b[2]) // 2, (b[1] + b[3]) // 2)
            if q >= 0 and root(q) not in at.get(("", p), ()): numbers["elsewhere"].append(f"{p}: M{k + 1} at {b[0] * um:.3f},{b[1] * um:.3f}")
    return at, kind_of, without, names, numbers, inside


def read_wires():
    """Named wire, metal piece and rectangle. Preserve the per-layer order."""
    for k, layer in enumerate(METALS):
        m = E.wire_nets(k, layer, None)
        o = array(6 * m)
        copied = E.wire_nets(k, layer, o)
        assert copied == m
        yield m, o


def detach_wires():
    """Finish all native net lookups before building the Verilog pin maps."""
    wires = list(read_wires())
    E.net_release.restype = None
    E.net_release.argtypes = []
    E.net_release()
    return wires


def compare(found, netlist, wire_data=None):
    """The report: what the netlist wants against what the shapes give."""
    at, kind_of, without, names, numbers, inside = found; top, ports, inst = netlist; faults = collections.defaultdict(list)
    if without: faults["pins_without_metal"] = list(without)
    if inside: faults["wires_on_the_inside_of_macros"] = inside
    if numbers["uncovered"]: faults["pins_of_lef_without_drawn_metal"] = numbers["uncovered"]
    if numbers["elsewhere"]: faults["pins_of_lef_on_another_net"] = numbers["elsewhere"]

    # what the netlist wants: net of every pin
    want = {}
    for i, (kind, pins) in inst.items():
        if kind_of.get(i) != kind: faults["instances"].append(f"{i}: {kind} in the netlist, {kind_of.get(i)} in the layout"); continue
        for p, net in pins.items():
            if net: want[i, p] = net
    for i, kind in kind_of.items():
        for s in SUPPLY:
            if (i, s) in at: want[i, s] = s
        if i not in inst and not re.match(r"(FILLER|TAPCELL|DECAP)", kind): faults["instances"].append(f"{i}: {kind} only in the layout")
    for p, net in ports: want["", p] = net
    for s in SUPPLY:
        if ("", s) in at: want["", s] = s
    for who in at:                                                                # an output that nobody uses must lie alone
        if who not in want: want[who] = "nothing, " + ".".join(who)
    # Each distinct (net, piece) pair needs one example pin for diagnostics.
    # Keep the first in the same order as the netlist, including on the rails.
    of_net, of_piece = collections.defaultdict(dict), collections.defaultdict(dict)
    for who, net in want.items():
        v = at.get(who)
        if not v:
            faults["pins_without_metal" if who[0] else "ports_without_metal" if who[1] in numbers["bare"] else "ports_without_label"].append(f"{'.'.join(who)} (net {net})"); continue
        for q in v:
            if q not in of_net[net]:
                of_net[net][q] = of_piece[q][net] = who
    for net, v in of_net.items():
        if len(v) > 1 and net not in ("1'b0", "1'b1"): faults["opens"].append(f"{net}: {len(v)} pieces, e.g. " + " | ".join(".".join(p) for p in list(v.values())[:3]))
    for q, v in of_piece.items():
        if len(v) > 1: faults["shorts"].append(f"{len(v)} nets on one piece: " + " | ".join(f"{net} ({'.'.join(p)})" for net, p in list(v.items())[:4]))
    constant = [f"{'.'.join(w)}" for w, net in want.items() if re.fullmatch(r"1'b[01x]", net)]
    # wires: the name the router gave them must be the net of the piece they lie on; a piece without any pin hangs in the air
    up = numbers["up"]; piece_net, loose, longest, wrong, wires = {q: next(iter(v)) for q, v in of_piece.items() if len(v) == 1}, {}, 0, 0, 0
    for k, (m, o) in enumerate(read_wires() if wire_data is None else wire_data):
        wires += m
        for i in range(m):
            q = o[6 * i + 1]; name = plain(names[o[6 * i]])
            while q in up: q = up[q]
            if q not in of_piece:
                longest = max(longest, o[6 * i + 4] - o[6 * i + 2], o[6 * i + 5] - o[6 * i + 3]); loose.setdefault(q, f"{name} on M{k + 1} at {o[6 * i + 2] * mdrc.E.gds_dbu():.3f},{o[6 * i + 3] * mdrc.E.gds_dbu():.3f}")
            elif q in piece_net and name in of_net and piece_net[q] != name: wrong += 1
    out = dict(top=top, instances=numbers["instances"], of_them_in_netlist=len(inst), pins=len(at), nets=len(of_net), ports=len(ports), polygons=numbers["polygons"], wires=wires,
               pieces_vdd=len(of_net.get("VDD", ())), pieces_vss=len(of_net.get("VSS", ())), vias_without_metal=numbers["vias_without_metal"], wires_with_another_name=wrong, pins_on_constants=len(constant),
               crumbs=len(loose), longest_crumb_um=round(longest * mdrc.E.gds_dbu(), 3), crumbs_at=list(loose.values())[:20], faults={k: len(v) for k, v in faults.items() if v}, examples={k: v[:8] for k, v in faults.items() if v})
    out |= dict(layout=numbers["layout"], own_pins_in_lef=numbers["own_pins"], macros=numbers["macros"])
    if numbers["supply_shapes_of_macros"]: out |= {k: numbers[k] for k in ("supply_shapes_of_macros", "of_them_without_a_wire")}
    out["clean"] = not out["faults"] and not wrong and not out["vias_without_metal"] and out["pieces_vdd"] == 1 and out["pieces_vss"] == 1
    return out


def main(gds, netlist, report, *lefs):
    t0 = time.time()
    found = extract(gds, lefs)
    wires = detach_wires()
    out = compare(found, read_netlist(netlist), wires)
    out["seconds"], out["memory_mb"] = round(time.time() - t0), resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    json.dump(out, open(report, "w"), indent=1); print(json.dumps(out)[:1500]); return out["clean"]


if __name__ == "__main__":
    sys.exit(0 if main(*sys.argv[1:]) else 1)
