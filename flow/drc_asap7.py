"""Rule check of an ASAP7 GDS with the KLayout deck of OpenROAD-flow-scripts.

  python3 drc_asap7.py <gds> <report.json> [jobs] [devices|metals]     in the ORFS container

"make drc" runs out of memory on blocks of 80 x 80 um (more than 14 GB for two).
This script runs the same rules in two parts:
  devices   transistor layers and V0, whole block, the deck's hierarchical mode
  metals    M1 to M9 with their vias, flat, in windows of about 16 um that see 2 um
            beyond their edge (the longest distance in these rules is 1.8 um).
            A marker counts in the window that holds its centre. The checked area
            of M1 to M9 must add up to that of the block, or the run fails.
Two statements of the deck make it need so much memory and are replaced:
  ACTIVE.LUP.1  grows every transistor by 30 um and then only asks whether a well
                tap touches the merged area. Replaced by the rule itself: the
                distance from each transistor to the nearest tap, at most 30 um.
  GATE.AUX.2    grows gates by 1 mm and intersects the result with the gates. That
                gives the gates back whatever the distance, so 10 nm is used.
Every place counts, also when the same cell causes it many times. Naming one part
runs that part alone and takes the other from the .lyrdb file of an earlier run.
"""
import collections
import json
import multiprocessing
import os
import re
import sys
import time
import types

FLOW = os.environ.get("ORFS_FLOW", "/OpenROAD-flow-scripts/flow")
sys.dont_write_bytecode = True
sys.path.insert(0, FLOW + "/util")
import klayout.db as db          # noqa: E402
import klayout.rdb as rdb        # noqa: E402
import klayout_drc               # noqa: E402

DECK = FLOW + "/platforms/asap7/drc/asap7_drc.py"
WINDOW, MARGIN = 16.0, 2.0
METALS, VIAS = (19, 20, 30, 40, 50, 60, 70, 80, 90), (18, 21, 25, 35, 45, 55, 65, 75, 85, 95)


def load_deck(part):
    src = open(DECK).read()
    first, metals = src.index("    ###   WELL\n"), src.index("    ###   M1\n")
    src = src[:metals] if part == "devices" else src[:first] + src[metals:]
    if part == "devices":
        src, n = re.subn(r"\n    \(active\.interacting\(gate\) & [np]select\)\.sized\(um\(30\)\).*?\n    \)(?=\n)", "", src, flags=re.S)
        assert n == 2 and "ACTIVE.LUP" not in src
        src, n = re.subn(re.escape("gate.sized(1 * deck.dbu, mm(1)).and_(gate)"), "gate.sized(1 * deck.dbu, nm(10)).and_(gate)", src)
        assert n == 1
    m = types.ModuleType("deck")
    exec(compile(src, DECK, "exec"), m.__dict__)
    return m


class Deck(klayout_drc.Deck):
    def output(self, data, name, description=None):
        cat = self.categories.get(name)
        if cat is None:
            cat = self.categories[name] = self.rdb.create_category(name)
        cat.description = description or cat.description
        cat.scan_collection(self.rdb_cell, db.CplxTrans(self.dbu), data, True)       # flat: one item per place


def devices(gds, lyrdb):
    deck = Deck(gds, lyrdb, "transistor layers", mode="deep", threads=2)
    load_deck("devices").drc(deck)
    deck.write()


def latchup(gds):
    ly = db.Layout()
    ly.read(gds)
    top = ly.top_cell()
    active, gate, nwell, nsel, psel = (db.Region(top.begin_shapes_rec(ly.layer(n, 0))).merged() for n in (11, 7, 1, 12, 13))
    mos, out = active.interacting(gate), {}
    for name, dev, tap in (("nmos", mos & nsel, (active & psel) - nwell), ("pmos", mos & psel, active & nsel & nwell)):
        lo, hi = 0, int(round(100 / ly.dbu))
        while (hi - lo) * ly.dbu > 0.01:                        # smallest growth of the taps that reaches every transistor
            mid = (lo + hi) // 2
            lo, hi = (lo, mid) if dev.not_interacting(tap.sized(mid).merged()).is_empty() else (mid, hi)
        out[name] = dict(devices=dev.count(), taps=tap.count(), farthest_um=round(hi * ly.dbu, 2))
    return out


def area(ly, box=None):
    top, r = ly.top_cell(), [db.Region(ly.top_cell().begin_shapes_rec(ly.layer(n, 0))).merged() for n in METALS]
    return [(x & db.Region(box) if box else x).area() for x in r] if top else [0] * len(METALS)


def open_layout(gds):
    global LY
    LY = db.Layout()
    LY.read(gds)


def metal_window(core):
    core = db.Box(*core)
    top, m = LY.top_cell(), int(round(MARGIN / LY.dbu))
    outer, w = core.enlarged(m, m), db.Layout()
    w.dbu = LY.dbu
    for i in LY.layer_indexes():
        w.insert_layer_at(i, LY.get_info(i))
    cell = w.cell(LY.clip_into(top.cell_index(), w, outer))
    cell.flatten(True)
    frame = db.Region(outer).edges()
    for n in VIAS:                                               # a via cut by the frame is not a via any more
        shapes = cell.shapes(w.layer(n, 0))
        whole = db.Region(shapes).merged().not_interacting(frame)
        shapes.clear()
        shapes.insert(whole)
    for i in w.layer_indexes():
        if w.get_info(i).layer not in METALS + VIAS:
            w.clear_layer(i)
    name = f"/tmp/window_{os.getpid()}.gds"
    w.write(name)
    deck = Deck(name, "/tmp/window.lyrdb", "window", mode="flat")
    load_deck("metals").drc(deck)
    found, inside = [], core.to_dtype(LY.dbu)
    for item in deck.rdb.each_item():
        cat = deck.rdb.category_by_id(item.category_id())
        for v in item.each_value():
            s = v.polygon() if v.is_polygon() else v.edge_pair() if v.is_edge_pair() else v.edge() if v.is_edge() else v.box()
            c = s.bbox().center()
            if inside.left <= c.x < inside.right and inside.bottom <= c.y < inside.top:
                found.append((cat.name(), v.to_s()))
    return found, {c.name(): c.description for c in deck.rdb.each_category()}, area(deck.layout, core)


def main(gds, report, jobs=None, only=None):
    t0, jobs, base = time.time(), int(jobs or os.cpu_count()), os.path.splitext(report)[0]
    ly = db.Layout()
    ly.read(gds)
    b = ly.top_cell().bbox()
    nx, ny = (max(1, round(size * ly.dbu / WINDOW)) for size in (b.width(), b.height()))
    xs, ys = [b.left + b.width() * i // nx for i in range(nx)] + [b.right + 1], [b.bottom + b.height() * i // ny for i in range(ny)] + [b.top + 1]
    cores = [(x, y, x2, y2) for y, y2 in zip(ys, ys[1:]) for x, x2 in zip(xs, xs[1:])]
    with multiprocessing.Pool(jobs, open_layout, (gds,)) as pool:
        dev = pool.apply_async(devices, (gds, base + "_devices.lyrdb")) if only != "metals" else None
        far = pool.apply_async(latchup, (gds,))
        if only != "devices":
            db_all, cats, seen = rdb.ReportDatabase("metals"), {}, [0] * len(METALS)
            db_all.top_cell_name = ly.top_cell().name
            cell = db_all.create_cell(ly.top_cell().name)
            for k, (found, names, checked) in enumerate(pool.imap_unordered(metal_window, cores), 1):
                seen = [p + q for p, q in zip(seen, checked)]
                for n, text in names.items():
                    if n not in cats:
                        cats[n] = db_all.create_category(n)
                        cats[n].description = text
                for n, value in found:
                    db_all.create_item(cell, cats[n]).add_value(rdb.RdbItemValue.from_s(value))
                print(f"{time.time() - t0:6.0f} s  metals window {k}/{len(cores)}  {db_all.num_items()} so far", flush=True)
            assert seen == area(ly), "the windows do not cover the block"
            db_all.save(base + "_metals.lyrdb")
        if dev:
            dev.get()
        far = far.get()
    rules, checked = collections.Counter(), 0
    for part in ("devices", "metals"):
        r = rdb.ReportDatabase("x")
        r.load(f"{base}_{part}.lyrdb")
        checked += sum(1 for _ in r.each_category())
        rules.update(r.category_by_id(i.category_id()).name() for i in r.each_item())
    out = dict(top=ly.top_cell().name, rules_checked=checked, violations=sum(rules.values()), by_rule=dict(rules.most_common()),
               latchup=far, seconds=round(time.time() - t0))
    json.dump(out, open(report, "w"), indent=1)
    print(json.dumps(out))


if __name__ == "__main__":
    main(*sys.argv[1:])
