"""Test shortening the free M4 end of net326, leaving the trunk and all vias intact."""
from pathlib import Path
import json
import klayout.db as db

def box(*nm):
    return db.Box(*(n * 4 for n in nm))

def test(shorter):
    layout = db.Layout()
    layout.read('clip.gds')
    top = layout.top_cell()
    assert layout.dbu == 0.00025
    layer = layout.layer(40, 0)
    targets = [box(22886, 67248, 22915, 67272)]
    if shorter == 62:
        targets.append(box(22853, 67248, 22886, 67272))
    stripe = box(22914, 67218, 22998, 67242)
    area = box(22800, 67180, 23000, 67330)
    terminal = box(22853, 67248, 22915, 67272)
    # The second patch is 29 by 24 nm, the first is 33 by 24 nm.
    original = db.Region(top.begin_shapes_rec(layer)).merged()
    shapes = list(top.shapes(layer).each_overlapping(area))
    assert any(s.property(1) == 'VDD' and s.bbox() == stripe for s in shapes)
    remove = [s for s in shapes if s.is_box() and s.box in targets and s.property(1) == 'net326']
    assert len(remove) == len(targets)
    for s in remove:
        top.shapes(layer).erase(s)
    new = db.Region(top.begin_shapes_rec(layer)).merged()
    delta = original ^ new
    changed = box(22915 - shorter, 67248, 22915, 67272)
    assert (delta ^ db.Region(changed)).is_empty()
    assert original.count() == new.count()
    cuts = {}
    for via in (35, 45):
        holes = db.Region(top.begin_shapes_rec(layout.layer(via, 0)))
        assert (holes & delta).is_empty()
        cuts[str(via)] = (holes & db.Region(area)).count()
    name = 'end_' + str(shorter)
    top.write(name + '.gds')
    result = dict(gds=name+'.gds', source='net326', neighbor='VDD',
                  removed_length_nm=shorter, removed_area_nm2=delta.area() / 16,
                  lateral_clearance_nm=(stripe.left - changed.left) / 4,
                  vertical_offset_nm=(terminal.bottom - stripe.top) / 4,
                  clip_M4_pieces=[original.count(), new.count()],
                  nearby_cuts=cuts, removed_metal_over_cuts=False)
    Path(name + '.json').write_text(json.dumps(result, indent=2) + '\n')
    print(result)

test(29)
test(62)
