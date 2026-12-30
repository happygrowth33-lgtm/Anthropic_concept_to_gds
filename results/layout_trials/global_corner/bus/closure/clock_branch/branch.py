"""Split the original edge A M4 clock spine at a vacant location."""
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from balance import (floorplan,room_for_bus,check,sha,require,adjust,groups,all_measure,all_edges,
                     access_at,PITCH,length,write_plan)
from slew import taps
LEAD='clknet_1_0_0_clk_regs'
TAIL='clk_edge_a_repeated'
Y=23370
def via(x):
    return [access_at(x,Y)]+[(f'M{i}',f'M{i+1}',0,0,x,Y,x+PITCH,Y+PITCH) for i in (2,3)]
def span(a,b):
    assert a<b
    return [('M4','M4',0,0,a,Y,b+PITCH,Y+PITCH)]
def validate(g):
    ends=[(t[4],t[5],1) for t in taps(g)]
    assert all(t[:2]==('M1','M2') for t in taps(g))
    check(g,ends)
def locate(want,master,free,mx):
    sites={2:5,3:6,4:7,'6f':10,8:12,10:14}[master]
    best=None
    for k in range(2890,5130):
        j=87
        if not free[j,k:k+sites].all():continue
        if (free[j,k-1] and not free[j,k-2]) or (free[j,k+sites] and not free[j,k+sites+1]):continue
        x=k*54
        # The input is on the east side. Keep both M1 access points
        # away from the bin boundaries, in two adjacent guide tiles.
        a=x+sites*54-36
        z=x+27
        bx=a//PITCH*PITCH
        if bx-PITCH!=z//PITCH*PITCH or min(a-bx,bx-z)<72:continue
        cand=(abs(bx-want),abs(a+z-2*bx),x,j*270,'R180' if mx[j,k] else 'MY',bx)
        if best is None or cand<best:best=cand
    assert best is not None and best[0]<2200
    return best[2:]
def plan(work,bus,prior,dest,variants):
    base=work/'upper'
    require(base/'short.ok')
    grid=floorplan(work/'inventory',base)
    old={LEAD:groups(work/'inventory/guides.tsv')[LEAD]}
    rows=old[LEAD]
    validate(rows)
    assert rows[30:31]==span(154470,279870) and rows[0][4:6]==(149340,131100)
    room=room_for_bus(bus,prior)
    for step in ['balanced','slew','upper']:
        for filename,sign in [('original',1),('trial',-1)]:
            for g in groups(work/step/(filename+'.tsv')).values():adjust(room,g,sign)
    assert room.min()>=0
    used=all_edges(old,room.shape)
    ref=sha(base/'short.odb')
    for tag in variants:
        size,location=tag.split('_')
        master=size[1:] if size.endswith('f') else int(size[1:])
        x,y,o,left=locate(int(location)*1000,master,*grid)
        new={LEAD:via(left)+span(left,279870)+rows[31:],TAIL:rows[:30]+span(154470,left-PITCH)+via(left-PITCH)}
        for g in new.values():validate(g)
        assert sorted(taps(rows)+[via(left)[0],via(left-PITCH)[0]])==sorted(taps(new[LEAD])+taps(new[TAIL]))
        assert len(taps(new[LEAD]))==5 and len(taps(new[TAIL]))==2
        cost=all_measure(new,used,room)
        assert np.all(used>=all_edges(new,room.shape)) and not any(v['new_overfull'] for v in cost.values())
        assert sum(map(length,new.values()))==length(rows)-PITCH
        spec=f'BUFx{master}_ASAP7_75t_R {x} {y} {o}'
        target=dest/tag
        write_plan(target,old,new,dict(source=ref,cell=spec,lead_nm=length(new[LEAD]),tail_nm=length(new[TAIL]),cost=cost))
        (target/'cell.txt').write_text(spec+'\n')
        print(tag,spec,left)
if __name__=='__main__':plan(*map(Path,sys.argv[1:5]),sys.argv[5:])
