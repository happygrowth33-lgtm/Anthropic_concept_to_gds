"""Run the full 265 non-latchup rules on 52 non-overlapping 270 nm cores."""
from pathlib import Path
from itertools import combinations
from collections import Counter
import json,sys,hashlib
import drc_asap7 as deck

if not __debug__:
    raise RuntimeError('Use assertions')


def check(gds, src, out):
    points=json.loads(src.read_text())
    assert len(points)==52 and len({p[0] for p in points.values()})==52
    for (_,x,y,_),(_,a,b,_) in combinations(points.values(),2):
        assert max(abs(x-a),abs(y-b))>=270
    deck.start(str(gds))
    assert deck.DBU==0.00025 and deck.MARGIN==2 and not deck.PLACES
    assert deck.mdrc.E.gds_top()==b'npu_flash_end'
    with gds.open('rb') as f:
        sha=hashlib.file_digest(f,'sha256').hexdigest()
    rows={}
    rules=None
    types=Counter()
    for key,(cell,x,y,orient) in points.items():
        box=[x-135,y-135,x+135,y+135]
        assert x-2135>545500 and x+2135<606000 and y-2135>1264500 and y+2135<1340000
        found,text,area,inside = deck.window(tuple(4*t for t in box))
        assert not inside and sum(area)>0
        active=sorted(k for k in text if not k.startswith('ACTIVE.LUP'))
        if rules is None:
            rules=active
        assert active==rules and len(active)==265
        rows[key]=dict(core_nm=box,instance=cell,markers=found,area_dbu2=area)
        types.update((r[0] for r in found))
        if len(rows)%10==0 or len(rows)==52:
            print('SITES',len(rows),dict(types),flush=True)
    out.write_text(json.dumps(dict(sha256=sha,halo_nm=2000,sites=rows,rules=rules,totals=types),indent=1)+'\n')


if __name__=='__main__':
    check(*map(Path,sys.argv[1:]))
