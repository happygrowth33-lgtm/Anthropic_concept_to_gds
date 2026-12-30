"""Collect left-side signal and power obstacles for the write-valid path."""
import sys,hashlib
from pathlib import Path
import klayout.db as db
gds=Path(sys.argv[1])
with gds.open('rb') as f:
    print('Source',hashlib.file_digest(f,'sha256').hexdigest(),flush=True)
layout=db.Layout()
layout.read(str(gds))
cell=layout.top_cell()
assert cell.name=='npu_rd_lane' and layout.dbu==0.00025
access=[(68000,541000,77900,548000),(1600,638000,8900,647000),
        (2100,911000,9300,928500),(69600,1012500,78300,1021248)]
for k in (70,65,60,55,50,45,40,35,30):
    boxes=[(0,541000,80500,647000),(0,910000,80500,1021248)] if k>=60 else access
    raw=set()
    for box in boxes:
        shapes=cell.begin_shapes_rec_overlapping(layout.layer(k,0),db.Box(*[v*4 for v in box]))
        while not shapes.at_end():
            shape=shapes.shape()
            if not shape.is_text():
                bb=shape.bbox().transformed(shapes.trans())
                raw.add((bb.left,bb.bottom,bb.right,bb.top))
            shapes.next()
    Path(f'layer{k}.txt').write_text(''.join('%d %d %d %d\n'%b for b in sorted(raw)))
    print('MASK',k,len(raw),flush=True)
print('READ_DONE')
