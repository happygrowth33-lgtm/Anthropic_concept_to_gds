"""Record routed obstacles around the lane's western signal corridor in GDS database units."""
import hashlib
import json
from pathlib import Path
import sys
import klayout.db as db

layout = db.Layout()
source = Path(sys.argv[1])
layout.read(str(source))
cell = layout.top_cell()
assert cell.name == 'npu_rd_lane' and layout.dbu == 0.00025
with source.open('rb') as f:
    h = hashlib.sha256()
    for buf in iter(lambda: f.read(1 << 20), b''):
        h.update(buf)
    assert h.hexdigest() == json.loads((Path(__file__).parent / 'measured/stream.json').read_text())['gds_sha256']
for tag, lo, hi in [('gate',330975,429885), ('data',673695,799245)]:
    for layer in (30,35,40,45,50,55,60,65,70,75):
        spaces = {}
        spans = [(lo-250,lo+5000),(hi-5000,hi+250)] if layer in (30,35,40,45,55,60,65) else [(lo-500,hi+500)]
        for start, end in spans:
            box = db.Box(0, 4 * start, 4 * 17000, 4 * end)
            shapes = cell.begin_shapes_rec_overlapping(layout.layer(layer, 0), box)
            while not shapes.at_end():
                shape = shapes.shape()
                if not shape.is_text():
                    b = shape.bbox().transformed(shapes.trans())
                    spaces[b.left,b.bottom,b.right,b.top] = None
                shapes.next()
        path = Path(f"{tag}.{layer}.txt")
        path.write_text(''.join('%d %d %d %d\n' % v for v in sorted(spaces)))
        print(tag,layer,len(spaces))
print("CORRIDOR_COMPLETE")
