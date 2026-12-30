"""Check routing intrusions against the pin footprint of the intended terminal on each child."""
from pathlib import Path
from collections import Counter
import sys
import json
from viewer import data
from arrays import sha


def check(paths):
    counts=Counter()
    contacts=[]
    for path in paths:
        for side,(layer,left,base,right,top) in enumerate(path['p']):
            overlaps=[]
            for level,x,b,u,t in path['r']:
                if side:b=max(2688,b)
                else:t=min(t,0)
                if b>=t:continue
                assert layer==level and left<=x<u<=right and base<=b<t<=top, ('off-pin',path['n'],side,level,x,b,u,t)
                overlaps.append([level,x,b,u,t])
            assert len(overlaps)==1, (path['n'],side,overlaps)
            _,x,b,u,t=overlaps[0]
            assert u-x==right-left and (b==2688 if side else t==0)
            contacts.append((u-x)*(t-b))
            counts[layer,t-b]+=1
    assert len(contacts)==4460
    return dict(internal_terminals=len(contacts),off_pin_shapes=0,via_cuts_inside_children=0,
            minimum_contact_nm2=min(contacts),contact_area_nm2=sum(contacts),
            groups=[dict(layer=k[0],depth_nm=k[1],count=v) for k,v in sorted(counts.items())])


if __name__=='__main__':
    if not __debug__:raise RuntimeError('requires assertions')
    geometry,choices,work=map(Path,sys.argv[1:])
    d=data(geometry,choices,work)
    result=check(d['paths'])
    result.update(scope='Parent signal shapes in the two child footprints, using matched terminal rectangles.',
                  gds_sha256=d['pg']['gds_sha256'],templates_sha256=sha(geometry/'npu_channel_trial.def'))
    # Shift a copy by 1 nm while retaining most of its original electrical contact.
    p=d['paths'][0]
    edge=next(r for r in p['r'] if r[2]<0)
    edge[1]+=1
    edge[3]+=1
    try:check(d['paths'])
    except AssertionError as exc:assert exc.args[0][0]=='off-pin',exc
    else:raise AssertionError('failed to detect partial overhang')
    result['one_nm_overhang_detected']=True
    print(result)
    (work/'access.json').write_text(json.dumps(result,indent=2)+'\n')
