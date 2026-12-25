"""Proof of connect.py: random opens and shorts are planted in a small layout, and KLayout's own net extraction is the judge.

  python3 connect_prove.py <report.json> <gds> <netlist.v> [errors] [seed]        0 errors: only the layout as it is (also large ones)
  python3 connect_prove.py macros <report.json> <gds> "<lefs>" [errors] [seed]     macros: windows around the edges of macros, errors also at
                                                                                 their pins and on their inside

For every error the pins must fall into the same groups on both engines, and connect.py must call the layout clean exactly
when these groups are those of the netlist.
"""
import collections
import json
import os
import random
import sys
import tempfile
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import klayout.db as db          # noqa: E402
import connect as C              # noqa: E402


def groups(at):
    """Pins by piece, as a set of sets, whatever the pieces are called."""
    g = collections.defaultdict(set)
    for who, pieces in at.items():
        for p in pieces: g[p].add(who)
    return {frozenset(v) for v in g.values()}


def by_klayout(gds, pins=None):
    """Which piece of metal every pin lies on. With the pins of macros {cell: {name: [(metal, box)]}} also the shapes of the top that touch
    metal on the inside of a macro which is no pin, and the pins that the macro's own drawn metal does not cover."""
    ly = db.Layout(); ly.read(gds); top = ly.top_cell(); l2n = db.LayoutToNetlist(top.name, ly.dbu); reg = {}; pins = pins or {}
    macros = [i for i in top.each_inst() if i.cell.name in pins]; hidden = sorted({i.cell.cell_index() for i in macros}); boxes = collections.defaultdict(list)
    for i in macros:
        for p, v in pins[i.cell.name].items():
            for k, *b in v: boxes[k].append(((C.plain(str(i.property(1))), p), i.trans * db.Box(*b)))
    def of_top(n):                                                                # what is not inside a macro
        it = top.begin_shapes_rec(ly.layer(n, 0))
        if hidden: it.unselect_cells(hidden)
        return db.Region(it)
    for n in C.METALS + C.VIAS:
        reg[n] = of_top(n)
        if n in C.METALS:
            for _, b in boxes[C.METALS.index(n)]: reg[n].insert(b)
        l2n.register(reg[n], f"L{n}"); l2n.connect(reg[n])
    for i, v in enumerate(C.VIAS): l2n.connect(reg[C.METALS[i]], reg[v]); l2n.connect(reg[v], reg[C.METALS[i + 1]])
    l2n.extract_netlist(); at = {}
    def ask(who, layer, p):
        net = l2n.probe_net(reg[layer], p)
        if net is not None: at.setdefault(who, set()).add(net.cluster_id)
    labels = {c.cell_index(): [(ly.get_info(l).layer, s.text.string, db.Point(s.text.x, s.text.y)) for l in ly.layer_indexes() if ly.get_info(l).datatype == 251 and ly.get_info(l).layer in C.METALS for s in c.shapes(l).each() if s.is_text()] for c in ly.each_cell()}
    for i in top.each_inst():
        for layer, name, p in labels[i.cell_index] if i.cell.name not in pins else (): ask((C.plain(str(i.property(1))), name), layer, i.trans * p)
    for l in ly.layer_indexes():
        if ly.get_info(l).layer in C.METALS:
            for s in top.shapes(l).each():
                if s.is_text(): ask(("", C.plain(s.text.string)), ly.get_info(l).layer, db.Point(s.text.x, s.text.y))
    if not macros: return at, set(), set()
    for k, v in boxes.items():
        for who, b in v: ask(who, C.METALS[k], b.center())
    up = {}                                                                       # the shapes of one pin are one net inside the macro
    def root(p):
        while p in up: p = up[p]
        return p
    for who in {w for v in boxes.values() for w, _ in v}:
        v = sorted({root(p) for p in at.get(who, ())}); up.update({p: v[0] for p in v[1:]})
    at = {w: {root(p) for p in v} for w, v in at.items()}; hits = set()
    for k, n in enumerate(C.METALS):
        mine = of_top(n); mine.merged_semantics = False
        for i in macros:
            its = db.Region(i.cell.begin_shapes_rec(ly.layer(n, 0))).transformed(i.trans); its.merged_semantics = False; hide = db.Region()
            for _, b in boxes[k]: hide.insert(b)
            free = its.not_interacting(hide); free.merged_semantics = False
            for p in mine.interacting(free).each():
                b = p.bbox() & its.bbox(); hits.add(f"{C.plain(str(i.property(1)))}: M{k + 1} at {b.left * ly.dbu:.3f},{b.bottom * ly.dbu:.3f}")      # as mdrc.cpp names it: the part over the macro's metal
    bare = set()
    for c in {i.cell.cell_index(): i.cell for i in macros}.values():
        metal = [db.Region(c.begin_shapes_rec(ly.layer(n, 0))) for n in C.METALS]
        if all(m.is_empty() for m in metal): continue                             # only an outline
        for p, v in pins[c.name].items():
            for k, *b in v:
                b = db.Box(*b); a = (db.Region(b) - metal[k]).area()
                if a: bare.add(f"{c.name}.{p}: M{k + 1} {b.width() * ly.dbu:.3f} x {b.height() * ly.dbu:.3f} um at {b.left * ly.dbu:.3f},{b.bottom * ly.dbu:.3f}, {100 * a / b.area():.0f} % without metal")
    return at, hits, bare


def plant(rnd, ly):
    """One error in the layout; returns what was done."""
    top = ly.top_cell(); what = rnd.choice("via wire cut rail bridge bridge cross cross shift swap".split()); vias = [i for i in top.each_inst() if i.cell.name.startswith("VIA_VIA") and len(i.cell.name) == 9]; cells = [i for i in top.each_inst() if not i.cell.name.startswith("VIA_") and not i.cell.name.startswith(("FILLER", "TAPCELL"))]
    wires = [(l, s) for l in ly.layer_indexes() if ly.get_info(l).layer in C.METALS and not ly.get_info(l).datatype for s in top.shapes(l).each() if (s.is_box() or s.is_path() or s.is_polygon()) and s.property(1) and (s.property(1) in C.SUPPLY) == (what == "rail")]
    if what == "via": i = rnd.choice(vias); t = f"{i.cell.name} at {i.trans.disp} away"; i.delete(); return what, t
    if what == "shift": i = rnd.choice(cells); i.transform(db.Trans(rnd.choice((-216, 216, 432)), 0)); return what, str(i.property(1))
    if what == "swap": a, b = rnd.sample(cells, 2); p, q = a.property(1), b.property(1); a.set_property(1, q); b.set_property(1, p); return what, f"{p} {a.cell.name} and {q} {b.cell.name}"
    l, s = rnd.choice(wires); b, n = s.bbox(), s.property(1); hor = b.width() > b.height()
    if what == "wire": top.shapes(l).erase(s); return what, f"{n} {b} away"
    if what in ("cut", "rail"):
        m = (b.center().x if hor else b.center().y); k = s.prop_id; top.shapes(l).erase(s); parts = (db.Box(b.left, b.bottom, m - 8, b.top), db.Box(m + 8, b.bottom, b.right, b.top)) if hor else (db.Box(b.left, b.bottom, b.right, m - 8), db.Box(b.left, m + 8, b.right, b.top))
        for p in parts:
            if p.width() > 0 and p.height() > 0 and p.left < p.right and p.bottom < p.top: top.shapes(l).insert(p, k)
        return what, f"{n} {b} in two"
    if what == "bridge": w = (b.height() if hor else b.width()) + 220; top.shapes(l).insert(b.enlarged(0, w // 2) if hor else b.enlarged(w // 2, 0)); return what, f"{n} {b} wider"
    i = rnd.choice(vias); top.insert(db.CellInstArray(i.cell.cell_index(), db.Trans(b.center()))); return what, f"{i.cell.name} on {n} at {b.center()}"


def main(report, gds, netlist, errors="100", seed="1"):
    rnd, nl, t0, rows = random.Random(int(seed)), C.read_netlist(netlist), time.time(), []; count = collections.Counter()
    want = {}
    for i, (kind, pins) in nl[2].items(): want.update({(i, p): n for p, n in pins.items() if n})
    want.update({("", p): n for p, n in nl[1]})
    for k in range(int(errors) + 1):
        ly = db.Layout(); ly.read(gds); done = plant(rnd, ly) if k else ("none", "the layout as it is"); tmp = tempfile.mktemp(suffix=".gds")
        if k: ly.write(tmp)
        path = tmp if k else gds; a, *_ = by_klayout(path); found = C.extract(path, []); out = C.compare(found, nl); b = {w: v for w, v in found[0].items()}
        if k: os.remove(tmp)
        same = groups(a) == groups(b) and a.keys() == b.keys()
        kinds = {C.plain(str(i.property(1))): i.cell.name for i in ly.top_cell().each_inst() if i.property(1)}
        net = {w: want.get(w) or (w[1] if w[1] in C.SUPPLY else f"alone {w}") for w in a}; g = collections.defaultdict(set)
        for w, n in net.items(): g[n].add(w)
        right = groups(a) == {frozenset(v) for v in g.values()} and set(want) <= set(a) and all(kinds.get(i) == kind for i, (kind, _) in nl[2].items())
        ok = same and out["clean"] == right; count[(done[0], "wrong layout" if not right else "still right", "seen by both" if ok else "DISAGREE")] += 1
        if not ok: rows.append(dict(error=done, same_groups=same, right_by_klayout=right, report={x: out[x] for x in ("clean", "faults", "examples", "vias_without_metal", "wires_with_another_name", "pieces_vdd", "pieces_vss")})); print("DISAGREE", json.dumps(rows[-1])[:700], flush=True)
        if k % 20 == 0: print(f"{time.time() - t0:.0f} s  {k} errors, {len(rows)} disagreements", flush=True)
    res = dict(layout=os.path.basename(gds), pins=len(want), errors=int(errors), disagreements=len(rows), by_kind={" / ".join(k): v for k, v in sorted(count.items())}, rows=rows[:10], proven=not rows, seconds=round(time.time() - t0))
    json.dump(res, open(report, "w"), indent=1); print(json.dumps(res)[:1500])


def cut(ly, w, full, placed):
    """The layout inside the window w: wires and vias of the top, and what the macros have there on their inside. A macro is here when one of its
    pins is: a memory has no layout, its cell is empty and KLayout does not find it by its place."""
    out = db.Layout(); out.dbu = ly.dbu; new = out.create_cell("window"); top = ly.top_cell(); made, pins = {}, collections.defaultdict(dict)
    layers = [l for l in ly.layer_indexes() if ly.get_info(l).datatype == 0 and ly.get_info(l).layer in C.METALS + C.VIAS]
    for l in layers:
        for s in top.shapes(l).each_touching(w):
            for p in (db.Region(s.polygon) & db.Region(w)).each():
                q = new.shapes(out.layer(ly.get_info(l))).insert(p.bbox() if p.is_box() else p)
                if s.property(1): q.set_property(1, s.property(1))
    for i in [i for i in top.each_touching_inst(w) if i.cell.name.startswith("VIA")] + [i for b, i in placed if b.touches(w)]:
        if i.cell.name not in made:
            c = made[i.cell.name] = out.create_cell(i.cell.name); near = i.trans.inverted() * w if i.cell.name in full else i.cell.bbox()
            for l in layers:
                r = db.Region(i.cell.begin_shapes_rec_touching(l, near)); r.merged_semantics = False
                for p in r.each(): c.shapes(out.layer(ly.get_info(l))).insert(p.bbox() if p.is_box() else p)
        elif i.cell.name in full: continue                                        # one of a kind in a window
        if i.cell.name in full:
            near = i.trans.inverted() * w
            for p, v in full[i.cell.name].items():
                v = [(k, *b) for k, *b in v if db.Box(*b).touches(near)]
                if v: pins[i.cell.name][p] = v
        q = new.insert(db.CellInstArray(made[i.cell.name].cell_index(), i.trans))
        if i.property(1): q.set_property(1, i.property(1))
    return out, {n: pins[n] for n in made if n in full}


def disturb(rnd, ly, pins, w):
    """One error at a macro: a wire or a via over its inside, a wire that misses its pin, two pins joined, a via away, a pin without part of its metal."""
    top = ly.top_cell(); what = rnd.choice("over over via_in shift away join bare bare".split()); macros = [i for i in top.each_inst() if i.cell.name in pins]; i = rnd.choice(macros); area = (i.trans * i.cell.bbox() if not i.cell.bbox().empty() else w) & w
    here = [(k, i.trans * db.Box(*b)) for v in pins[i.cell.name].values() for k, *b in v if (i.trans * db.Box(*b)).touches(w)]; wires = [(l, s) for l in ly.layer_indexes() if ly.get_info(l).layer in C.METALS for s in top.shapes(l).each() if s.is_box()]
    vias = [v for v in top.each_inst() if v.cell.name.startswith("VIA")]; x, y = rnd.randint(area.left, area.right), rnd.randint(area.bottom, area.top)
    if what == "bare" and here:
        k, b = rnd.choice(here); b = i.trans.inverted() * b; w, h = max(4, b.width() // rnd.choice((1, 2, 3))), max(4, b.height() // rnd.choice((1, 4, 8))); x, y = rnd.randint(b.left, b.right - w), rnd.randint(b.bottom, b.top - h); hole = db.Box(x, y, x + w, y + h)
        l = ly.layer(C.METALS[k], 0); there = db.Region(i.cell.begin_shapes_rec(l)); i.cell.shapes(l).clear(); i.cell.shapes(l).insert(there - db.Region(hole)); return what, f"M{k + 1} {hole} of {i.cell.name}"
    if what == "over" or not wires or not vias: k = rnd.randrange(1, 6); d = db.Box(x, y, x + 96, y + 800) if k % 2 == 0 else db.Box(x, y, x + 800, y + 96); top.shapes(ly.layer(C.METALS[k], 0)).insert(d); return "over", f"M{k + 1} {d}"
    if what == "via_in": v = rnd.choice(vias); top.insert(db.CellInstArray(v.cell.cell_index(), db.Trans(db.Point(x, y)))); return what, f"{v.cell.name} at {x},{y}"
    if what == "away": v = rnd.choice(vias); t = f"{v.cell.name} at {v.trans.disp}"; v.delete(); return what, t
    if what == "join" and here:
        k, b = rnd.choice(here); d = b.enlarged(rnd.choice((0, 400)), rnd.choice((0, 400))); top.shapes(ly.layer(C.METALS[k], 0)).insert(d); return what, f"M{k + 1} {d}"
    l, s = rnd.choice(wires); b = s.box; d = rnd.choice((-192, -96, 96, 192)); s.box = b.moved(*((0, d) if b.width() > b.height() else (d, 0))); return "shift", f"{b} by {d}"


def macros(report, gds, lefs, errors="80", seed="1"):
    """At random pins of macros: a window of 6 um, as it is and with one error; pieces, touched insides and pins without metal must be the same
    on both engines."""
    rnd, t0, rows, count = random.Random(int(seed)), time.time(), [], collections.Counter(); full = C.read_lef(lefs.split()); ly = db.Layout(); ly.read(gds); top = ly.top_cell(); half = int(3 / ly.dbu); found_inside = found_bare = 0
    kinds = collections.defaultdict(list)
    for i in top.each_inst():
        if i.cell.name in full: kinds[i.cell.name].append(i)
    frame = {n: sum((db.Box(*b) for v in full[n].values() for _, *b in v), db.Box()) for n in kinds}; placed = [(i.trans * frame[n] + i.bbox(), i) for n, v in kinds.items() for i in v]
    solid = [n for n in sorted(kinds) if not kinds[n][0].cell.bbox().empty()]                       # with a layout: two windows of three, only there is an inside
    for k in range(int(errors)):
        i = rnd.choice(kinds[rnd.choice(solid if solid and k % 3 else sorted(kinds))]); m, *b = rnd.choice(full[i.cell.name][rnd.choice(sorted(full[i.cell.name]))]); c = (i.trans * db.Box(*b)); c = db.Point(rnd.randint(c.left, c.right), rnd.randint(c.bottom, c.top))
        w = db.Box(c.x - half, c.y - half, c.x + half, c.y + half); part, pins = cut(ly, w, full, placed); done = disturb(rnd, part, pins, w) if k % 4 else ("none", "as it is"); tmp = tempfile.mktemp(suffix=".gds"); part.write(tmp)
        a, hits, bare = by_klayout(tmp, pins); C.read_lef = lambda _: {n: dict(v) for n, v in pins.items()}; at, _, _, _, numbers, inside = C.extract(tmp, []); os.remove(tmp)
        same = groups(a) == groups(at) and a.keys() == at.keys() and hits == set(inside) and bare == set(numbers["uncovered"]); found_inside += bool(hits); found_bare += bool(bare)
        count[(done[0], ("inside touched" if hits else "inside free") + (", pins without metal" if bare else ""), "same on both" if same else "DISAGREE")] += 1
        if not same: rows.append(dict(window=str(w), cell=i.cell.name, error=done, only_klayout=sorted(hits - set(inside))[:4], only_here=sorted(set(inside) - hits)[:4], bare_only_klayout=sorted(bare - set(numbers["uncovered"]))[:4], bare_only_here=sorted(set(numbers["uncovered"]) - bare)[:4], pins=[len(a), len(at)], groups=[len(groups(a)), len(groups(at))])); print("DISAGREE", rows[-1], flush=True)
        if k % 20 == 0: print(f"{time.time() - t0:.0f} s  {k} windows, {len(rows)} disagreements", flush=True)
    untouched = sum(v for (e, h, _), v in count.items() if e == "none" and h == "inside touched")
    res = dict(layout=top.name, windows=int(errors), disagreements=len(rows), windows_with_pins_without_metal=found_bare, windows_with_the_inside_touched=found_inside, of_them_without_a_planted_error=untouched, by_kind={" / ".join(k): v for k, v in sorted(count.items())}, rows=rows[:10], proven=not rows and found_inside > 5 and found_bare > 5, seconds=round(time.time() - t0))
    json.dump(res, open(report, "w"), indent=1); print(json.dumps(res)[:1500])


if __name__ == "__main__":
    macros(*sys.argv[2:]) if sys.argv[1] == "macros" else main(*sys.argv[1:])
