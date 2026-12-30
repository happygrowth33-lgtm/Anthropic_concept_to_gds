"""Compensate faster SRAM address launches on the shared clock trunk."""
from branch import *
def horizontal(z,x,u,y):
    assert min(u-x,x)>0
    return [(f'M{z}',f'M{z}',0,0,x,y,u+PITCH,y+PITCH)]
def layer_change(x,y,bottom,top):
    return [(f'M{i}',f'M{i+1}',0,0,x,y,x+PITCH,y+PITCH) for i in range(bottom,top)]
def test(work,bus,prior,dest,tags):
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
    for tag in tags:
        size,location,span2=tag.split('_')
        master=int(size[1:])
        x,y,o,left=locate(int(location)*1000,master,*grid)
        # Reuse the existing M2 access at the 3_0 tap, then return
        # to M6 within the span of free tracks. No floating stubs.
        start,end,row=238260,257070,112860
        assert rows[51:54]==horizontal(6,start,end,row)+layer_change(start,row,4,6)
        n=int(span2)
        assert 0<n<=24
        mid=start+PITCH*n
        restore=horizontal(2,start,mid,row)+layer_change(mid,row,2,6)+horizontal(6,mid,end,row)
        new={LEAD:via(left)+span(left,279870)+rows[31:51]+restore+rows[54:],
             TAIL:rows[:30]+span(154470,left-PITCH)+via(left-PITCH)}
        for g in new.values():validate(g)
        assert sorted(taps(rows)+[via(left)[0],via(left-PITCH)[0]])==sorted(taps(new[LEAD])+taps(new[TAIL]))
        assert len(taps(new[LEAD]))==5 and len(taps(new[TAIL]))==2
        cost=all_measure(new,used,room)
        assert not any(v['new_overfull'] for v in cost.values())
        assert sum(map(length,new.values()))==length(rows)-PITCH
        spec=f'BUFx{master}_ASAP7_75t_R {x} {y} {o}'
        target=dest/tag
        write_plan(target,old,new,dict(source=ref,cell=spec,lead_nm=length(new[LEAD]),tail_nm=length(new[TAIL]),m2_nm=mid-start,cost=cost))
        (target/'cell.txt').write_text(spec+'\n')
        print(tag,spec,left,mid)
if __name__=='__main__':test(*map(Path,sys.argv[1:5]),sys.argv[5:])
