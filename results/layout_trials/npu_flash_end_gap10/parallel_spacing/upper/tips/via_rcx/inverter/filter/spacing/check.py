"""Retest the original and I126 in the same, non-overlapping marker windows."""
from pathlib import Path
import hashlib,json,sys
from collections import Counter
import drc_asap7 as deck
if not __debug__:raise RuntimeError('Enable checks')
where=Path('/work')
tag=sys.argv[1]
assert tag in ['original','I126']
gds=where/(tag+'.gds')
plan=json.loads((where/'plan.json').read_text())
with gds.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
deck.start(str(gds))
assert not deck.PLACES and deck.DBU==.00025 and deck.MARGIN==2
assert deck.mdrc.E.gds_top()==b'npu_flash_end'
records=[]
rules=None
prev=[]
for i,box in enumerate(plan['cores_nm']):
    a,b,c,d=box
    x,y,u,v=plan['border_nm']
    assert a-2000>x and b-2000>y and c+2000<u and d+2000<v
    assert all(a>t[2] or t[0]>c or b>t[3] or t[1]>d for t in prev)
    prev.append(box)
    hits,names,area,inside=deck.window(tuple(t*4 for t in box))
    assert not inside and sum(area)>0
    keys=sorted(k for k in names if not k.startswith('ACTIVE.LUP'))
    if rules is None:rules=keys
    assert rules==keys and len(rules)==265
    records.append(dict(core_nm=box,markers=hits,area_dbu2=area))
    if (i+1)%10==0:print(tag,i+1,len(plan['cores_nm']),flush=True)
markers=Counter((t,w,*b) for r in records for t,w,b,_ in r['markers'])
wanted=Counter((t,'wires',*b) for t,*b in plan['parent'])
print(tag, 'markers',sum(markers.values()), 'matched',sum((markers&wanted).values()), 'extra',sum((markers-wanted).values()))
report=dict(tag=tag,sha256=sha,source_sha256=plan['views'][tag],rules=rules,halo_nm=2000,rows=records,
            global_drc=False,latchup=False)
(where/(tag+'.json')).write_text(json.dumps(report,indent=1)+'\n')
if tag=='original':assert not wanted-markers
