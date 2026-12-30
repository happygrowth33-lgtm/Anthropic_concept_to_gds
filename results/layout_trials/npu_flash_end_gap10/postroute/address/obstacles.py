"""Read relevant M3–M7 rectangles from the unchanged R2 stream, including power."""
import sys,hashlib
from pathlib import Path
import klayout.db as db
gds=Path(sys.argv[1])
with gds.open('rb') as f:
    print('R2 source',hashlib.file_digest(f,'sha256').hexdigest(),flush=True)
layout=db.Layout()
layout.read(str(gds))
cell=layout.top_cell()
assert cell.name=='npu_rd_lane' and layout.dbu==0.00025
access=[(91100,541000,97600,547000),(150000,636000,156000,644000),
        (90000,776000,101000,784000),(86600,1015000,94100,1021230),
        (150000,656000,156000,662000)]
for k in (70,65,60,55,50,45,40,35,30):
    boxes=[(75000,540000,158976,1021248)] if k>=60 else access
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
