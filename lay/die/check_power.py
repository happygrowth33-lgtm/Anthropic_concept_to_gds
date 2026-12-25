#!/usr/bin/env python3
"""Does every supply pin hang on the bumps of its rail, and on no other?   c.sh check_power.py   -> out/check_power.json

Whole die, thick metal: every bump of VCCT and of VSS lies on a bar of its rail, every other bump alone.
Its rules from the LEF, which the deck does not have: at least 3 um between two shapes, 2 um wide, 20 to 80 % of the area.
Windows of 0.2 x 0.25 mm over every kind of part (the grid repeats): all metals from the stripes of the macros (M7, in the strip M8) up to
the bumps as one net extraction; the stripes carry the name of their net from the LEF. There must be exactly two nets, VDD and VSS;
pieces that the border of the window cuts off do not count.
"""
import collections
import json
import sys
import klayout.db as db
import geo
import parts

OUT = geo.LAY / "die/out"
D = json.loads((OUT / "die.json").read_text()); VDD = D["power"]["vdd_rail"]
ly = db.Layout(); ly.read(str(OUT / "hbf_base_die.gds.gz")); dbu = ly.dbu; top = ly.top_cell()
BUMPS = json.loads((geo.LAY / "die/bumps.json").read_text())
res, bad = {}, 0

# ---------------------------------------------------------------- thick metal of the whole die
pad = db.Region(top.begin_shapes_rec(ly.layer(96, 0))).merged()
e = db.LayoutToNetlist("pad", dbu); e.register(pad, "Pad")
t = db.Texts()
for i, (r, x, y) in enumerate(BUMPS): t.insert(db.Text(str(i), db.Trans(round(x / dbu), round(y / dbu))))
e.register(t, "t"); e.connect(pad); e.connect(pad, t); e.extract_netlist()
bars, alone, mixed, seen = collections.Counter(), collections.Counter(), 0, 0
for c in e.netlist().each_circuit():
    for n in c.each_net():
        if not n.name: continue
        rails = [BUMPS[int(i)][0] for i in n.name.split(",")]; seen += len(rails)
        if len(rails) == 1: alone[rails[0]] += 1
        elif len(set(rails)) == 1 and rails[0] in (VDD, "VSS"): bars[rails[0]] += 1
        else: mixed += 1
single = alone[VDD] + alone["VSS"]                                          # a bar with one bump is possible only at the ends of the field
res["thick metal"] = dict(bumps=seen, bars=dict(bars), alone=dict(alone), mixed=mixed)
bad += mixed + single + (seen != len(BUMPS))
near, thin = pad.space_check(round(2.9995 / dbu), False, db.Region.Euclidian).count(), pad.width_check(round(2 / dbu)).count()
field = db.DBox(-4700, -7160, 4700, 5680); cover = round((pad & db.Region(field.to_itype(dbu))).area() * dbu * dbu / field.area(), 3)
res["thick metal"] |= dict(closer_than_3_um=near, narrower_than_2_um=thin, share_of_the_area=cover); bad += near + thin + (not 0.2 < cover < 0.8)
print("thick metal:", res["thick metal"], flush=True)

# ---------------------------------------------------------------- windows
MAC = {n: parts.load(n) for n in parts.SIZE}
X = 405.0                                                                    # bumps of VCCT at 423 and 458, of VSS at 558 and 593
WIN = {"strip": (X, 4500, X + 200, 4750), "registers": (X, 1900, X + 200, 2150), "middle": (-60, geo.PHY_Y - 260, 40, geo.PHY_Y - 5),
       "no parts": (X, -3000, X + 200, -2750), "outer end": (geo.MID + 4 * geo.BAND_W - 50, geo.PHY_Y - 260, geo.MID + 4 * geo.BAND_W + 50, geo.PHY_Y - 5)}
CHAIN = [("M7", 70), ("V7", 75), ("M8", 80), ("V8", 85), ("M9", 90), ("V9", 95), ("Pad", 96)]
for win, (x0, y0, x1, y1) in WIN.items():
    box = db.DBox(x0, y0, x1, y1); ib = box.to_itype(dbu)
    reg = {n: db.Region(top.begin_shapes_rec_touching(ly.layer(l, 0), box)) & db.Region(ib) for n, l in CHAIN if n != "M7"}
    reg["M7"] = db.Region(); txt = {"M7": db.Texts(), "M8": db.Texts(), "Pad": db.Texts()}; pins = collections.Counter()
    for kind, cell, inst, x, y, w, h, mir in D["places"]:
        if cell not in MAC or not MAC[cell].power and cell != parts.STRIP: continue
        tr = db.DCplxTrans(1, 0, False, x, y) if not mir else db.DCplxTrans(db.DTrans(db.DTrans.M90, x + w, y))
        if not db.DBox(x, y, x + w, y + h).overlaps(box): continue
        pw = MAC[cell].power
        if not pw:                                                          # strip as an outline: straps of the plan
            s = json.loads((geo.LAY / "plan/channel.json").read_text())["power"]; pw = {"VDD": [], "VSS": []}
            for k in range(int((h - 2 * s["offset"]) / 2.16) + 1):
                yy = s["offset"] + 2.16 * k; pw[("VDD", "VSS")[k % 2]].append(("M8", 1.08, yy - s["width"] / 2, w - 1.08, yy + s["width"] / 2))
        for net, rs in pw.items():
            for l, *r in rs:
                b = db.DBox(*r).transformed(tr) & box
                if l not in ("M7", "M8") or b.empty() or b.width() * b.height() == 0: continue
                if l == "M7": reg["M7"].insert(b.to_itype(dbu))
                c = b.center().to_itype(dbu); txt[l].insert(db.Text(net, db.Trans(c.x, c.y))); pins[net] += 1
    for r, x, y in BUMPS:
        if box.contains(db.DPoint(x, y)): txt["Pad"].insert(db.Text({VDD: "VDD"}.get(r, r), db.Trans(round(x / dbu), round(y / dbu))))
    e = db.LayoutToNetlist(win, dbu)
    for n in reg: e.register(reg[n], n); e.connect(reg[n])
    for n in txt: e.register(txt[n], n + "t"); e.connect(reg[n], txt[n])
    for (a, _), (b, _) in zip(CHAIN, CHAIN[1:]): e.connect(reg[a], reg[b])
    e.extract_netlist()
    nets, cut = collections.Counter(), 0
    inside = ib.enlarged(-2, -2)
    for c in e.netlist().each_circuit():
        for n in c.each_net():
            name = "+".join(sorted(set(n.name.split(",")))) if n.name else "without name"
            if "+" not in name and nets[name] or not n.name:                # a second piece: is it cut off by the window only?
                bb = db.Box()
                for k in reg: bb += e.shapes_of_net(n, reg[k], True).bbox()
                if not bb.inside(inside): cut += 1; continue
            nets[name] += 1
    wrong = {k: v for k, v in nets.items() if "+" in k or k in ("VDD", "VSS") and v > 1 or k == "without name"}
    res[win] = dict(stripes=dict(pins), nets=dict(nets), pieces_that_go_on_outside=cut); bad += len(wrong)
    print(f"{win:10s} stripes with a name {dict(pins)}  nets {dict(nets)}, {cut} pieces go on outside  {'WRONG ' + str(wrong) if wrong else 'right'}", flush=True)
json.dump(res, open(OUT / "check_power.json", "w"), indent=1)
print("supply as it should be" if not bad else f"{bad} differences"); sys.exit(bool(bad))
