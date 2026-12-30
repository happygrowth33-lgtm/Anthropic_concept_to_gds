"""Site-constrained trial on direct AO21 outputs feeding the four activation lanes.

Use the complete fanout of all four pins for every proposed change. Compare
half-perimeter wirelength (HPWL) as a placement estimate only. No layer or
routing demand is inferred from HPWL. The actual checkpoint is left untouched.
"""
from bisect import bisect_left
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import sys


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def rows(p):
    with p.open() as f:
        yield from csv.reader(f,delimiter='\t')


def hp(box):
    return box[2]+box[3]-box[0]-box[1]


def bounds(xy):
    x,y=zip(*xy)
    return min(x),min(y),max(x),max(y)


def extended(box,x,y):
    x1,y1,x2,y2=box
    return max(0,x-x2,x1-x)+max(0,y-y2,y1-y)+x2-x1+y2-y1


def main(root,out):
    out.mkdir(exist_ok=True,parents=True)
    drivers={int(bit):driver for bit,driver in rows(root/'drivers.tsv')}
    assert set(drivers)==set(range(1856)) and len(set(drivers.values()))==1856
    # The upper macro edge is y=127872 nm, the external bus pins are at y=134742 nm.
    free={}
    orient={}
    for x,y,x2,y2,o,w in rows(root/'rows.tsv'):
        x,y,x2,y2,w=map(int,(x,y,x2,y2,w))
        if y<128520 or y2>133920:continue
        assert x%54==x2%54==0 and y2-y==270 and w==54
        orient[y]=o
        live=free.setdefault(y,bytearray(12000))
        lo,hi=max(252000,x)//54,min(640000,x2)//54
        if hi>lo:live[lo:hi]=b'\1'*(hi-lo)
    assert len(free)==20
    names=set(drivers.values())
    cells={}
    masters={}
    for cell,m,x,y,X,Y,o,isfixed in rows(root/'cells.tsv'):
        x,y,X,Y=map(int,(x,y,X,Y))
        if cell in names:
            assert m.startswith('AO21') and o in ('R0','MX') and isfixed=='0' and Y-y==270
            cells[cell]=x,y,(X-x)//54,o
            masters[cell]=m
        if Y<=min(free) or y>=134000:continue
        for ry,live in free.items():
            if y<ry+270 and Y>ry:
                lo,hi=x//54,(X+53)//54
                live[lo:hi]=bytes(hi-lo)
    assert len(cells)==1856
    nets=defaultdict(dict)
    connections=defaultdict(dict)
    for n,i,p,io,x,y in rows(root/'fanout.tsv'):
        assert (i,p) not in nets[n]
        nets[n][i,p]=(int(x),int(y))
        if i in names:connections[i][p]=n
    assert len(nets)==5686 and sum(map(len,nets.values()))==15036
    initial={n:hp(bounds(v.values())) for n,v in nets.items()}
    original=initial.copy()
    act,sel,dat,inner=set(),set(),set(),set()
    jobs=[]
    count=Counter()
    for bit,i in drivers.items():
        pins=connections[i]
        assert set(pins)=={'Y','A1','A2','B'}
        n=pins['Y']
        assert n==f'u_gather.u_act.y_data[{bit}]'
        act.add(n)
        targets=[v for (id,p),v in nets[n].items() if id!=i and 'u_lane' in id]
        if len(targets)!=1:continue
        count['direct_output']+=1
        pick=[k for k in ('A1','A2') if pins[k]==f'r_data[{bit}]']
        if len(pick)!=1:continue
        count['direct_both']+=1
        pi=pick[0]
        pc='A2' if pi=='A1' else 'A1'
        assert ('PORT',pins[pi]) in nets[pins[pi]]
        assert len(nets[n])==2
        dat.add(pins[pi]);sel.add(pins[pc]);inner.add(pins['B'])
        if cells[i][1]>=127872:continue
        count['below_upper_edge']+=1
        tx,ty=targets[0]
        assert ty==127830
        jobs.append((-initial[n],bit,i,tx,ty,pi,pc))
    assert count['direct_output']==1620
    assert not ((dat&inner)|(dat&sel)|(inner&sel)|(act&(dat|inner|sel)))
    moves=[]
    used=set()
    # Require one free site on each side of the destination. Keep the same cell orientation.
    legal={}
    for ry,live in free.items():
        for width in (6,7):
            legal[ry,width]=[j for j in range(1,len(live)-width) if live[j-1:j+width+1]==b'\1'*(width+2)]
    for _,bit,cell,tx,ty,pi,pc in sorted(jobs):
        x0,y0,w,o=cells[cell]
        keys=['Y',pi,'B',pc]
        group=[connections[cell][k] for k in keys]
        assert len(set(group))==4 and w in (6,7)
        xy=[nets[n][cell,p] for p,n in zip(keys,group)]
        others=[bounds([v for k,v in nets[n].items() if k!=(cell,p)]) for p,n in zip(keys,group)]
        before=[initial[n] for n in group]
        anchors=[tx,others[1][0],others[1][2],others[2][0],x0]
        candidate=None
        for ry in free:
            if orient[ry]!=o:continue
            options=legal[ry,w]
            tried=set()
            for target in anchors:
                index=bisect_left(options,round((target-(xy[0][0]-x0))/54))
                for j in (index,index-1,index+1,index-2):
                    if not (0<=j<len(options)):continue
                    col=options[j]
                    if col in tried:continue
                    tried.add(col)
                    if free[ry][col-1:col+w+1]!=b'\1'*(w+2):continue
                    x1=col*54
                    dx,dy=x1-x0,ry-y0
                    after=[extended(box,x+dx,y+dy) for box,(x,y) in zip(others,xy)]
                    delta=[v-u for u,v in zip(before,after)]
                    if delta[0]>-4000 or delta[1]>5000 or delta[2]>25000:continue
                    if after[3]>original[group[3]]+4000:continue
                    if sum(delta)>-2500:continue
                    score=(sum(delta),delta[0],abs(dx)+abs(dy),x1,ry)
                    if candidate is None or score<candidate[0]:candidate=score,after
        if candidate is None:continue
        score,after=candidate
        x1,ry=score[-2:]
        for k,n,(x,y),new_len in zip(keys,group,xy,after):
            nets[n][cell,k]=(x+x1-x0,y+ry-y0)
            initial[n]=new_len
            assert new_len==hp(bounds(nets[n].values()))
        col=x1//54
        free[ry][col:col+w]=bytes(w)
        moves.append([cell,x0,y0,x1,ry,o,masters[cell],bit,*[v-u for u,v in zip(before,after)]])
        used.update(group)
    assert moves and len(moves)==len({m[0] for m in moves})
    delta={n:initial[n]-v for n,v in original.items()}
    assert sum(delta.values())==sum(sum(x[8:]) for x in moves)
    def group_stats(sub):
        sub=set(sub)
        return dict(nets=len(sub),before_um=sum(original[n] for n in sub)/1000,after_um=sum(initial[n] for n in sub)/1000,
                    changed=sum(delta[n]!=0 for n in sub),worse=sum(delta[n]>0 for n in sub),
                    change_um=sum(delta[n] for n in sub)/1000)
    fields=['instance','from_x','from_y','to_x','to_y','orientation','type','bit','y_data_delta_nm','r_data_delta_nm','branch_delta_nm','control_delta_nm']
    with (out/'gather_moves.tsv').open('w',newline='') as f:
        writer=csv.writer(f,delimiter='\t',lineterminator='\n')
        writer.writerow(fields);writer.writerows(moves)
    result=dict(input_sha256={k:sha(root/k) for k in ('cells.tsv','rows.tsv','fanout.tsv','drivers.tsv')},
                candidate_gates=len(drivers),filters=count,placed=len(moves),by_lane=Counter(row[7]//464 for row in moves),
                all_groups=group_stats(nets),affected=group_stats(used),outputs=group_stats(used&act),inputs=group_stats(used&dat),
                branch=group_stats(used&inner),control=group_stats(used&sel),
                scope="Coordinate-only HPWL at all pins of every touched signal net, counted once. No timing, routing, or DRC claim.")
    assert sum(result[k]['nets'] for k in ['outputs','inputs','branch','control'])==len(used)
    (out/'gather_screen.json').write_text(json.dumps(result,indent=2)+'\n')
    print(count, 'moves',len(moves),result['affected'])
    print('delta um', {k:result[k]['change_um'] for k in ('outputs','inputs','branch','control')})


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
