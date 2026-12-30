"""Run all local project rules before and after three candidate register changes."""
import json,hashlib,sys
from pathlib import Path
import drc_asap7 as deck
if not __debug__:raise ValueError()
stage=Path('/work')
version=sys.argv[1]
assert version in ('base','trial')
path=stage/(version+'.gds')
data=json.loads((stage/'cases.json').read_text())
h=hashlib.sha256(path.read_bytes()).hexdigest()
assert h==data[{'base':'before','trial':'after'}[version]]
deck.start(str(path))
assert deck.DBU==.00025 and deck.MARGIN==2 and not deck.PLACES
assert deck.mdrc.E.gds_top()==b'npu_flash_end'
results=[]
for entry in data['cases']:
    x,y=entry['x'],entry['y']
    rect=[x-1500,y-1500,x+2650,y+1800]
    hits,names,area,inside=deck.window(tuple(k*4 for k in rect))
    assert not inside and sum(area)>0
    keys=sorted(k for k in names if not k.startswith('ACTIVE.LUP'))
    assert len(keys)==265
    results.append(dict(core=rect,net=entry['source'],found=hits,metal=area,rules=len(keys)))
    print('CHECK',entry['source'],len(keys),len(hits))
(stage/(version+'.json')).write_text(json.dumps(dict(sha256=h,windows=results,halo_nm=2000,
    global_drc=False,latchup=False),indent=2)+'\n')
