"""Render the merged M7 GDS and the four transitions to the long upper routes in KLayout."""
import sys
from pathlib import Path
import klayout.db as db
import klayout.lay as lay

gds, out = map(Path, sys.argv[1:3])
shifted = sys.argv[3:] == ["--shifted"]
assert shifted or not sys.argv[3:]
gate_y = 429.392 if shifted else 429.520
d = db.Layout()
d.read(str(gds))
cell = d.top_cell()
bounds = cell.dbbox(d.layer(235, 0))
assert cell.name == 'npu_rd_lane' and d.dbu == 0.00025
assert abs(bounds.width()-158.976) < 1e-6 and abs(bounds.height()-1021.248) < 1e-6
view = lay.LayoutView()
for key, value in [('background-color','#ffffff'),('grid-visible','false'),('text-visible','false')]:
    view.set_config(key,value)
view.show_layout(d,True)
view.max_hier()
view.clear_layers()
for layer, color in [(20,0x86B6EF),(30,0x2A78D6),(40,0x1BAF7A),(50,0xEDA100),
                     (60,0xE34948),(70,0x4A3AA7),(80,0x4A3AA7),(90,0x4A3AA7)]:
    s=lay.LayerProperties()
    s.source_layer, s.source_datatype = layer, 0
    s.fill_color = s.frame_color = color
    s.dither_pattern = 0
    s.width = 0
    view.insert_layer(view.end_layers(),s)

def draw(tag, box, width):
    height=round(width*box.height()/box.width())
    view.save_image_with_options(str(out/(tag+'.png')),width,height,0,2,0,box,False)
    print('GDS_IMAGE',cell.name,tag,box,width,height,flush=True)

draw('npu_rd_lane',bounds,608)
draw('overview',bounds,184)
# Fixed windows in micrometres. M2 through M7, identical colour map to render_gds.py.
for tag, x, y in [('clock_lower',1.360,331.280),('clock_upper',1.360,gate_y),
                  ('data_lower',15.248,673.872),('data_upper',15.248,798.928)]:
    draw(tag,db.DBox(x-0.9,y-1.05,x+0.9,y+1.05),420)

if shifted:
    draw('spacing', db.DBox(1.05,428.98,4.58,430.01),1260)
