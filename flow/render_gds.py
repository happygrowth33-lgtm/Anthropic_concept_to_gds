"""Render the routed metals of a GDS, the same colour for the same metal level.
  python3 render_gds.py <asap7|gt3|gt2n> <gds> <png> [pixels per um]
Runs in the ORFS container (klayout module), without a display.
"""
import sys

import klayout.db as db
import klayout.lay as lay

node, gds, png = sys.argv[1:4]
scale = float(sys.argv[4]) if len(sys.argv) > 4 else 12
# GDS numbers of M2 to M9: ASAP7 counts in tens, GT3 and GT2N in fives.
metal = [20, 30, 40, 50, 60, 70, 80, 90] if node == "asap7" else [30, 35, 40, 45, 50, 55, 60, 65]
color = [0x86B6EF, 0x2A78D6, 0x1BAF7A, 0xEDA100, 0xE34948, 0x4A3AA7, 0x4A3AA7, 0x4A3AA7]
view = lay.LayoutView()
for key, value in (("background-color", "#ffffff"), ("grid-visible", "false"), ("text-visible", "false")):
    view.set_config(key, value)
layout = db.Layout()
layout.read(gds)
for cell in layout.cells("*_abstract"):                      # GT3 tie cells: no shapes, only a name tag
    layout.delete_cell(cell.cell_index())
box = max(layout.top_cells(), key=lambda c: c.bbox().area()).dbbox(); scale = min(scale, 8000 / max(box.width(), box.height()))      # a block of 1.9 mm by 9 um would need gigabytes
view.show_layout(layout, True)
view.max_hier()
view.clear_layers()
for number, c in zip(metal, color):
    p = lay.LayerProperties()
    p.source_layer, p.source_datatype = number, 0
    p.fill_color = p.frame_color = c
    p.dither_pattern = 0
    p.width = 0
    view.insert_layer(view.end_layers(), p)
box = layout.top_cell().dbbox(layout.layer(235, 0))          # block outline
side = round(max(box.width(), box.height()) * scale)
view.save_image_with_options(png, side, side, 0, 2, 0, box, False)
print(layout.top_cell().name, node, f"{box.width():.1f} x {box.height():.1f} um", side)
