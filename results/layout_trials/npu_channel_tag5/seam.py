"""Create a diagnostic GDS containing only the channel seam and its terminal metal."""
import csv
import json
import sys
from pathlib import Path

import klayout.db as db
from verify_channel import verify, HIGH

folder = Path(sys.argv[1])
geometry = {}
stats = verify(folder, geometry)
layout = db.Layout()
layout.dbu = 0.00025
top = layout.create_cell('npu_channel_signal_seam')
layers = {k:layout.layer(v,0) for k,v in {'M5':50,'V5':55,'M6':60,'V6':65,'M7':70}.items()}
for layer, rects in geometry.items():
    shapes = top.shapes(layers[layer])
    for x,y,u,v,_ in rects:
        shapes.insert(db.Box(4*x,4*y,4*u,4*v))
with (folder/'pairs.tsv').open() as f:
    pairs = list(csv.DictReader(f,delimiter='\t'))
for child, key, dy in [('npu_strip','from',0),('npu_flash_end','to',HIGH)]:
    want = {r[key] for r in pairs}
    assert len(want)==stats['internal_nets']
    for row in (folder/(child+'.txt')).read_text().splitlines():
        if not row.startswith('PORT '):
            continue
        _,name,direction,layer,*box=row.split()
        if name in want:
            x,y,u,v=map(int,box)
            top.shapes(layers[layer]).insert(db.Box(4*x,4*(y+dy),4*u,4*(v+dy)))
            want.remove(name)
    assert not want
path = folder/'signal_seam.gds'
layout.write(str(path))
check = db.Layout()
check.read(str(path))
assert check.top_cell().name==top.name and check.dbu==layout.dbu
# Independently count connected islands of the metal under the vias on each layer.
counts={}
for layer, idx in layers.items():
    copy_layer=check.layer(layout.get_info(idx))
    before=db.Region(top.begin_shapes_rec(idx))
    after=db.Region(check.top_cell().begin_shapes_rec(copy_layer))
    assert (before^after).is_empty()
    counts[layer] = after.merged().size()
n=stats['paths']
bridge=n.get('M7_M6_M5_M6_M7',0)
jogs=n['M7_M6_M7']+bridge
assert counts['M5']==n['straight_M5']+bridge, counts
assert counts['V5']==2*bridge, counts
assert counts['M7']==n['straight_M7']+2*jogs, counts
assert counts['M6']==jogs+bridge and counts['V6']==2*jogs, counts
print('SEAM_GDS_READBACK_OK',counts)
(folder/'seam_islands.json').write_text(json.dumps(counts,indent=2)+'\n')
