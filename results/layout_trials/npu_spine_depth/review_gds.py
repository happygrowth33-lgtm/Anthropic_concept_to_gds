"""KLayout detail windows in µm on the routed spine, from the original GDS."""
from pathlib import Path
import sys
import klayout.db as db
import klayout.lay as lay

source=Path(sys.argv[1])
dest=Path(sys.argv[2])
layout=db.Layout()
layout.read(str(source))
top=layout.top_cell()
assert top.name=='npu_spine'
bounds=top.dbbox(layout.layer(235,0))
assert abs(bounds.width()-5.184)<0.001 and abs(bounds.height()-6594.864)<0.001
view=lay.LayoutView()
for k,v in [('background-color','#ffffff'),('grid-visible','false'),('text-visible','false')]:
    view.set_config(k,v)
view.show_layout(layout,True)
view.max_hier()
view.clear_layers()
for num,col in [(20,0x86B6EF),(30,0x2A78D6),(40,0x1BAF7A),(50,0xEDA100),(60,0xE34948),(70,0x4A3AA7)]:
    prop=lay.LayerProperties()
    prop.source_layer,prop.source_datatype=num,0
    prop.fill_color=prop.frame_color=col
    prop.dither_pattern=0
    prop.width=0
    view.insert_layer(view.end_layers(),prop)
windows={'bottom':0,'root':3444.832,'branch':3974.660,'top':bounds.height()-8}
for name,y in windows.items():
    box=db.DBox(-0.08,y,5.264,y+8)
    view.save_image_with_options(str(dest/(name+'.png')),401,600,0,2,0,box,False)
    print(name,box)
