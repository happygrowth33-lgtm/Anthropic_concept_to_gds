"""Remove the detour through the redundant VIA34. Keep the three branch tips fixed."""
import json
from pathlib import Path
import klayout.db as db

def box(*nm):
    return db.Box(*(v * 4 for v in nm))

layout = db.Layout()
layout.read('clip.gds')
top = layout.top_cell()
assert top.name == 'weight_stage_ctl' and layout.dbu == 0.00025
region = box(22600, 67000, 23100, 67400)
layers = (25, 30, 35, 40, 45)
def metal():
    return {ly: db.Region(top.begin_shapes_rec(layout.layer(ly,0))).merged() for ly in layers}

old = metal()
def unique_shape(layer, bounds):
    choices = [s for s in top.shapes(layout.layer(layer,0)).each_overlapping(region)
               if s.bbox() == box(*bounds) and s.property(1) == 'net326']
    assert len(choices) == 1, (layer, bounds)
    return choices[0]

# Shorten the upper horizontal run. Shift the vertical segment two M3 tracks
# to the existing junction at x=22.761. Extend only the lower M4 to meet it.
for bounds in ((22886,67248,22915,67272), (22853,67248,22886,67272), (22749,67248,22845,67272)):
    unique_shape(40, bounds).delete()
vertical = unique_shape(30, (22824,67107,22842,67269))
vertical.transform(db.Trans(-72 * 4, 0))
lower = unique_shape(40, (22821,67104,23352,67128))
assert lower.is_path()
path = lower.path
assert list(path.each_point()) == [db.Point(22833*4,67116*4),db.Point(23340*4,67116*4)]
path.points = [db.Point(22761*4,67116*4),db.Point(23340*4,67116*4)]
lower.path = path
def via(x,y):
    result = [i for i in top.each_inst() if i.trans.disp == db.Vector(4*x,4*y)
              and layout.cell(i.cell_index).name == 'VIA_VIA34']
    assert len(result) == 1
    return result[0]
via(22761,67260)
via(22833,67260).delete()
via(22833,67116).transform(db.Trans(-72 * 4, 0))
via(22761,67116)
new = metal()
assert all((old[layer] ^ new[layer]).is_empty() for layer in (25,45))
assert (old[35]-new[35]).count() == 2 and (new[35]-old[35]).count() == 1
assert old[35].count() - new[35].count() == 1
assert new[40].count() == old[40].count()
assert new[30].count() == old[30].count() - 1
for layer in (30,40):
    assert ((new[35] - new[layer]) & db.Region(region)).is_empty()
top.write('direct.gds')
stats = dict(changed_net='net326', shifted_M3_nm=-72, removed_V3_count=1,
             cut_count_before=old[35].count(), cut_count_after=new[35].count(),
             M3_connected_pieces=[old[30].count(), new[30].count()],
             M4_connected_pieces=[old[40].count(), new[40].count()],
             VDD_start_nm=22914, M4_end_nm=22781, lateral_clearance_nm=133,
             metal_delta_nm2={str(layer): (new[layer].area()-old[layer].area())/16 for layer in (30,40)})
print(stats)
Path('direct.json').write_text(json.dumps(stats, indent=2)+'\n')
