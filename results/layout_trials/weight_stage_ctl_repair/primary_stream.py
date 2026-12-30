"""Check the added cells in the actual merged GDS and cut the M4 site."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
import sys
import klayout.db as db

path = Path(sys.argv[1])
with path.open('rb') as stream:
    digest = hashlib.sha256()
    for data in iter(lambda: stream.read(1048576), b''):
        digest.update(data)
layout = db.Layout()
layout.read(str(path))
top = layout.top_cell()
assert layout.dbu == 0.00025 and top.name == 'weight_stage_ctl'
with Path(__file__).with_name('buffers.csv').open() as f:
    rows = list(csv.DictReader(f))
assert len(rows) == 10 and len({r['buffer'] for r in rows}) == 1
master = rows[0]['buffer']
positions = Counter()
total = 0
for inst in top.each_inst():
    total += 1
    if inst.cell.name != master:
        continue
    assert inst.size() == 1
    t = inst.trans
    assert t.angle == 0
    x, y = t.disp.x, t.disp.y
    if t.is_mirror():
        y -= 270 * 4
    assert x % 4 == y % 4 == 0
    positions[x//4, y//4] += 1
sites = [(int(row['x_nm']), int(row['y_nm'])) for row in rows]
assert len(set(sites)) == len(sites) and all(positions[p] == 1 for p in sites)
summary = dict(top=top.name, layout_sha256=digest.hexdigest(), dbu_um=layout.dbu,
               top_references=total, cell=master, instances=sum(positions.values()),
               verified_buffer_origins_nm=sites)
print(json.dumps(summary))
Path('primary_stream.json').write_text(json.dumps(summary, indent=2)+'\n')
source = layout.clip(top.cell_index(), db.Box(*(n*4 for n in (17000,61000,29000,73000))))
out = db.Layout()
out.dbu = layout.dbu
clip = out.create_cell(top.name)
clip.copy_tree(layout.cell(source))
clip.write('slew1.gds')
