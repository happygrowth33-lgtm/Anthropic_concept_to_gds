"""Isolate net326's patch with a halo for independent spacing checks."""
import sys
import klayout.db as db

def box(*nm):
    return db.Box(*(n * 4 for n in nm))

layout = db.Layout()
layout.read(sys.argv[1])
top = layout.top_cell()
print('DBU', layout.dbu, top.name)
assert layout.dbu == 0.00025 and top.name == 'weight_stage_ctl'
source = layout.clip(top.cell_index(), box(17000, 61000, 29000, 73000))
trial = db.Layout()
trial.dbu = layout.dbu
clip = trial.create_cell(top.name)
clip.copy_tree(layout.cell(source))
clip.write('clip.gds')
metal = trial.layer(40, 0)
target = box(22886, 67248, 22915, 67272)
nearby = box(22810, 67160, 23000, 67355)
for shape in clip.shapes(metal).each_overlapping(nearby):
    print('M4', shape, shape.bbox() == target)
print('Union', (db.Region(clip.begin_shapes_rec(metal)) & db.Region(nearby)).merged())
