#!/usr/bin/env python3
"""Pins that are only promised: python3 pin_gaps.py <gds or gds.gz> [...]      needs klayout, no LEF, no netlist

Our layouts mark a pin with a shape on <metal>/251; a mask only has <metal>/0. For the top cell and for every block inside it: how many
pins are not covered completely by drawn metal, and at how many places of the level above its wire touches the pin shape but no drawn metal
of the block, which is an open circuit. Repair for both: python3 mdrc.py pins <gds>.
"""
import collections, sys
import klayout.db as db

NAME = {19: "M1", 20: "M2", 30: "M3", 40: "M4", 50: "M5", 60: "M6", 70: "M7", 80: "M8", 90: "M9"}
bad = 0
for path in sys.argv[1:]:
    ly = db.Layout(); ly.read(path); top = ly.top_cell(); print(f"{path.split('/')[-1]}: top {top.name}")
    pin_layers = [(l, ly.layer(ly.get_info(l).layer, 0), NAME[ly.get_info(l).layer]) for l in ly.layer_indexes() if ly.get_info(l).datatype == 251 and ly.get_info(l).layer in NAME]
    for c in ly.each_cell():
        pins = [(s.bbox(), m, n) for l, m, n in pin_layers for s in c.shapes(l).each() if not s.is_text()]
        if not pins: continue
        bare, metal_at = collections.Counter(), []
        for b, m, n in pins:
            metal = db.Region(c.begin_shapes_rec_touching(m, b)); metal_at.append(metal); bare[n] += (db.Region(b) - metal).area() > 0
        opens = collections.Counter(); placed = 0
        for i in top.each_inst() if c.cell_index() != top.cell_index() else ():
            if i.cell_index != c.cell_index(): continue
            for a in range(max(1, i.na)):
                for d in range(max(1, i.nb)):
                    t = i.trans if not i.is_regular_array() else db.Trans(i.a * a + i.b * d) * i.trans; placed += 1
                    for (b, m, n), metal in zip(pins, metal_at):
                        q = t * b; it = top.begin_shapes_rec_touching(m, q); it.unselect_cells([c.cell_index()]); above = db.Region(it)
                        if not above.is_empty() and above.interacting(metal.transformed(t)).is_empty(): opens[n] += 1
        n = sum(bare.values()); bad += n + sum(opens.values())
        print(f"  {c.name}: {len(pins)} pin shapes, {n} without complete metal {dict(+bare)}; placed {placed} times, {sum(opens.values())} open to the wires above {dict(opens)}", flush=True)
sys.exit(bool(bad))
