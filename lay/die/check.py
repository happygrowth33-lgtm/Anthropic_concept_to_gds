#!/usr/bin/env python3
"""Is what touches on the die what the netlist connects?   c.sh check.py   -> out/check.json, one line per part of the die

netlist    out/net/net.json.gz (netlist.sh): hbf_base_die.sv elaborated, the RTL that is simulated
geometry   out/hbf_base_die.gds.gz: places of the macros and all wires drawn between them; pins of the macros from their LEF
Method: the pins of all macros and the wires go as shapes into KLayout's net extraction (M3, V3, M4, V4, M5), every pin with a label.
Then every extracted net must hold exactly the pins of one net of the netlist: pins of two nets together are a short, pins of a net
in two places are an open. The die is taken in nine pieces, eight times two channels and the wires of the always-on part; no signal
between two channels exists apart from the latter.
Last, the metals that reach the edge of a macro with a layout must be its pins, or it could touch a neighbour unseen; and every pin
must have metal at the edge.
"""
import collections
import gzip
import json
import sys
import klayout.db as db
import geo
import parts
import pinmap

OUT = geo.LAY / "die/out"
D = json.loads((OUT / "die.json").read_text())
LAYERS = {"M3": 30, "V3": 35, "M4": 40, "V4": 45, "M5": 50}

# ---------------------------------------------------------------- netlist
mod = json.load(gzip.open(OUT / "net/net.json.gz"))["modules"]["hbf_base_die"]
CELL = {n: c["connections"] for n, c in mod["cells"].items()}
PORT = {n: p["bits"] for n, p in mod["ports"].items()}
SB = mod["netnames"]["sb_rst_n"]["bits"]                    # the sideband reset of each PHY; the port of the module is only one of them


def bit(conn, pin):
    n, i = (pin[:-1].split("[") + ["0"])[:2] if pin.endswith("]") else (pin, 0)
    return conn[n][int(i)]


def instance(name):
    """Name of a part in die.json -> its instance in the netlist"""
    if name in ("u_aon",) or name.startswith("side"): return name
    c = int(name.split("[")[1].split("]")[0]); s = int(c >= 8); k = c - 8 if s else 7 - c; m = k // 2
    base = f"side[{s}].pair[{m}].strip[{1 - k % 2 if m % 2 == 0 else k % 2}].ch."
    return base + "u_ch" if name.startswith("strip") else base + "u_chain." + name.split("].", 1)[1] + ".u"


def phy_net(c, pin):                                        # pins of the frames are ports of the module
    if pin == "phy_sb_rst_n": return SB[c]
    n, i = (pin[:-1].split("[") + ["0"])[:2] if pin.endswith("]") else (pin, 0)
    return PORT[n][c * (len(PORT[n]) // 16) + int(i)]


FIELD = {}                                                  # pin of hbf_die_pins -> port of the module and bit, for channel c, half h
for n in geo.planned_strip()[1]:
    if not n.startswith("pins_"): h, s = geo.pins_signal(n); FIELD[f"{h}.d_{s}"] = n


def field_net(c, pin, chain):
    if pin not in FIELD: return bit(CELL[chain[int(pin[0])]], pin[2:])                    # clk_o, rst_n_o: they end in the frame
    n, i = (FIELD[pin][:-1].split("[") + ["0"])[:2] if FIELD[pin].endswith("]") else (FIELD[pin], 0)
    return PORT[n][c * (len(PORT[n]) // 16) + int(i)]


# ---------------------------------------------------------------- geometry
ly = db.Layout(); ly.read(str(OUT / "hbf_base_die.gds.gz")); dbu = ly.dbu
top = ly.top_cell()
MAC = {n: parts.load(n) for n in parts.SIZE}
inst = collections.defaultdict(list)
for i in top.each_inst(): inst[ly.cell(i.cell_index).name].append(i.dcplx_trans)
placed = {}                                                 # name -> (cell, transformation), only if the GDS has it there
for kind, cell, name, x, y, w, h, mir in D["places"]:
    t = db.DCplxTrans(1, 0, False, x, y) if not mir else db.DCplxTrans(db.DTrans(db.DTrans.M90, x + w, y))
    assert any(a.is_mirror() == t.is_mirror() and (a.disp - t.disp).length() < 0.001 for a in inst[cell]), f"{name} is not in the GDS"
    placed[name] = (cell, t)
FRAMES = {"hbf_ucie_phy_frame": "phy", "hbf_vertical_frame": "field", "hbf_gpio_frame": "gpio", "hbf_analog_frame": "analog"}
wires = {c: [(l, s.dbbox()) for l, k in LAYERS.items() for s in ly.cell(c).shapes(ly.layer(k, 0)).each()] for c in ("hbf_die_jog_top", "hbf_die_jog_bot", "hbf_die_cap")}


def extract(names, pins_of):
    """names: parts of the die; pins_of(name) -> [(pin, net or None)]: pins to look at. Returns shorts, opens, nets, pins."""
    reg = {l: db.Region() for l in LAYERS}; txt = {l: db.Texts() for l in ("M4", "M5")}
    want, label = collections.Counter(), []
    for name in names:
        cell, t = placed[name]
        for l, b in wires.get(cell, ()): reg[l].insert(b.transformed(t).to_itype(dbu))
        if cell in wires: continue
        geom = MAC[cell].pins if cell in MAC else {k: tuple(v) for k, v in D["pins"][FRAMES[cell]].items()}
        for pin, net in pins_of(name):
            l, x0, y0, x1, y1 = geom[pin]
            b = db.DBox(x0, y0, x1, y1).transformed(t).to_itype(dbu)
            reg[l].insert(b); txt[l].insert(db.Text(str(len(label)), db.Trans(b.center().x, b.center().y)))
            label.append((name, pin, net)); want[net] += 1
    e = db.LayoutToNetlist("piece", dbu)
    for l in LAYERS: e.register(reg[l], l)
    for l in txt: e.register(txt[l], l + "t"); e.connect(reg[l], txt[l])
    for l in LAYERS: e.connect(reg[l])
    for a, b in (("M3", "V3"), ("V3", "M4"), ("M4", "V4"), ("V4", "M5")): e.connect(reg[a], reg[b])
    e.extract_netlist()
    shorts, opens, seen, alone = [], [], 0, 0
    for c in e.netlist().each_circuit():
        for net in c.each_net():
            if not net.name: alone += 1; continue            # a wire without any pin
            got = [label[int(i)] for i in net.name.split(",")]
            seen += len(got)
            nets = {n for _, _, n in got}
            if len(nets) > 1: shorts.append([g[:2] for g in got[:4]])
            elif len(got) != want[got[0][2]] and got[0][2] not in ("0", "1"): opens.append([g[:2] for g in got[:4]])
    assert seen == len(label), (seen, len(label))
    return dict(pins=len(label), nets=len(want), shorts=shorts, opens=opens, wires_without_pin=alone)


BUS = ("m_all", "m_cmd", "m_rsp", "f_all", "f_cmd", "f_rsp", "l_", "r_all", "r_cmd", "r_rsp")
result, bad = {}, 0
for s in (0, 1):
    for m in range(4):
        band = f"side[{s}].pair[{m}].u_band"
        chans = [7 - 2 * m - k if s == 0 else 8 + 2 * m + k for k in (0, 1)]
        names = [band] + [f"{p}[{c}]" for c in chans for p in ("phy", "jog_top", "strip", "jog_bot", "field")] + \
                [f"pins[{c}].ch[{h}].step[{k}]" for c in chans for h in (0, 1) for k in range(geo.STAGES)]

        def pins_of(name):
            cell = placed[name][0]
            if cell == "hbf_ucie_phy_frame": c = int(name[4:-1]); return [(p, phy_net(c, p)) for p in D["pins"]["phy"]]
            if cell == "hbf_vertical_frame":
                c = int(name[6:-1]); chain = [instance(f"pins[{c}].ch[{h}].step[{geo.STAGES - 1}]") for h in (0, 1)]
                return [(p, field_net(c, p, chain)) for p in D["pins"]["field"]]
            conn = CELL[instance(name)]
            return [(p, bit(conn, p)) for p in MAC[cell].pins if not (cell.startswith("hbf_die_band") and p.startswith(BUS))]
        result[band] = extract(names, pins_of)

bands = [f"side[{s}].pair[{m}].u_band" for s in (0, 1) for m in range(4)]


def pins_of(name):
    cell = placed[name][0]
    if cell == "hbf_gpio_frame": return [(p, bit(PORT, "refclk" if p == "clk" else p)) for p in D["pins"]["gpio"]]
    if cell == "hbf_analog_frame": return [(p, bit(PORT, p)) for p in D["pins"]["analog"]]
    return [(p, bit(CELL[name], p)) for p in MAC[cell].pins if cell == parts.AON or p.startswith(BUS)]


result["always-on part"] = extract(bands + ["u_aon", "gpio", "analog", "cap[0]", "cap[1]"], pins_of)
for n, r in result.items():
    bad += len(r["shorts"]) + len(r["opens"])
    print(f"{n:24s} {r['pins']:7d} pins {r['nets']:7d} nets   shorts {len(r['shorts'])}  opens {len(r['opens'])}  loose wires {r['wires_without_pin']}", *(r["shorts"][:2] + r["opens"][:2]))

# ---------------------------------------------------------------- the metal of a macro at its edge is its pins, no more and no less
for n, p in MAC.items():
    if not p.run: continue
    c = ly.cell(n); extra = missing = 0
    frame = db.Region(db.DBox(0, 0, p.width, p.height).to_itype(dbu)); rim = frame - frame.sized(-round(0.010 / dbu))
    for l, k in {**LAYERS, "M1": 19, "M2": 20, "M6": 60, "M7": 70}.items():
        metal = (db.Region(c.begin_shapes_rec(ly.layer(k, 0))) & rim).merged()
        pins = db.Region([db.DBox(*r).to_itype(dbu) for m, *r in p.pins.values() if m == l])
        extra += (metal - pins).count(); missing += ((pins & rim) - metal).count()
    result[f"edge of {n}"] = dict(no_pin=extra, pin_without_metal=missing); bad += extra + missing
    print(f"{n}: {extra} metals at the edge that are no pins, {missing} pins without metal")
json.dump(result, open(OUT / "check.json", "w"))
print("connected as the netlist says" if not bad else f"{bad} differences"); sys.exit(bool(bad))
