"""Select short M5/M6 routes between the link and the four R2 lane outlines.

Signal pins stay on their measured tracks. A single 48 nm horizontal shift
would put the two VIA56 cuts too close. Use a free M5 or M7 column and two M6
segments for that case, for power obstructions and for shared pin columns.
"""
from pathlib import Path
from collections import Counter, defaultdict
import csv
import hashlib
import json
import sys

LOW,HIGH = 1098966,1109034
def rows(d,name):
    with (d/name).open() as src:
        return list(csv.DictReader(src,delimiter='\t'))

def main(d):
    pins=defaultdict(list)
    used=Counter()
    for t in rows(d,'pins.tsv'):
        assert (t['layer'],t['width'],t['height'],t['n_iterm'],t['n_bterm'])==('M5','24','84','2','0')
        x,y=int(t['x']),int(t['y'])
        assert x%48==12 and y==dict(npu_link_host=HIGH,npu_rd_lane=LOW)[t['cell']]
        pins[t['net']].append((y,x,t['dir']))
        used[x]+=1
    power=set()
    blocked_y=[]
    rails7=[]
    for t in rows(d,'rails.tsv'):
        x,y,u,v=[int(t[k]) for k in ['x1','y1','x2','y2']]
        if t['layer']=='M5':
            assert u-x==24 and (x+12)%48==12
            power.add(x+12)
        if t['layer']=='M7':
            rails7.append((x,u))
        if t['layer']=='M6':
            blocked_y.append((y,v))
    free7=set(range(16,649728,64))
    for l,r in rails7:
        free7.difference_update(range(l//64*64-176,r+210,64))
    assert all(min(max(l-x,x-r) for l,r in rails7)>=168 for x in free7)
    pair={}
    for name,items in pins.items():
        if len(items)==1:
            continue
        (lo,x,left),(hi,u,right)=sorted(items)
        assert (lo,hi)==(LOW,HIGH) and {left,right}=={'INPUT','OUTPUT'}
        assert abs(u-x)<=192
        pair[name]=(x,u)
    assert len(pair)==3007 and len(pins)==3329
    groups={}
    for name,(x,u) in pair.items():
        if x==u:
            assert x not in power
            groups[name]='straight'
        elif x in power or u in power:
            groups[name]='rail'
        elif used[x]>1 or used[u]>1:
            groups[name]='shared'
        elif abs(x-u)==48:
            groups[name]='adjacent'
        else:
            groups[name]='single'
    # Keep M6 tracks 128 nm apart around any other jog. Reserve clearance
    # for via pads, end-of-line checks and rail shapes.
    tracks=defaultdict(list)
    def legal(y,a,b):
        assert y%64==16
        if any(l-128<=y<=r+128 for l,r in blocked_y):
            return False
        p,q=sorted([a,b])
        return all(q+160<=l or p>=r+160 for row in (y-64,y,y+64) for l,r in tracks[row])
    def select(a,b,lo,hi,mid):
        opts=range(lo+(16-lo)%64,hi+1,64)
        return next((y for y in sorted(opts,key=lambda v:abs(v-mid)) if legal(y,a,b)),None)
    def use(y,x,u):
        assert abs(x-u)>=96 and legal(y,x,u)
        tracks[y].append(sorted((x,u)))
    plan=[]
    spare=set()
    for k in sorted(pair,key=lambda n:(dict(straight=0,rail=1,shared=2,adjacent=3,single=4)[groups[n]],pair[n],n)):
        x,u=pair[k]
        g=groups[k]
        c=low=high=0
        if g=='single':
            low=select(x,u,1103000,1106450,1104600)
            assert low is not None
            use(low,x,u)
        elif g!='straight':
            candidates=[]
            for dx in range(-1440,1441,48):
                alt=x+dx
                if alt in used or alt in power or alt in spare or min(abs(alt-x),abs(alt-u))<96:
                    continue
                candidates.append((abs(alt-x)+abs(alt-u),abs(alt-x),alt))
            # M7 is spare above the gap except at the measured M7 power straps.
            # Penalize the upper detour unless the pin columns are crowded.
            for alt in range(x//64*64+16-1792,x+1792,64):
                if alt not in free7 or alt in spare or min(abs(alt-x),abs(alt-u))<96:
                    continue
                candidates.append((abs(alt-x)+abs(alt-u)+480,abs(alt-x),alt))
            for _,_,c in sorted(candidates):
                low=select(x,c,LOW+206,1099540 if x in power else 1101600,1099340 if x in power else 1100450)
                high=select(u,c,1108520 if u in power else 1106610,HIGH-206,1108670 if u in power else 1107800)
                if low and high:
                    use(low,x,c)
                    use(high,u,c)
                    spare.add(c)
                    break
            else:
                raise ValueError((k,x,u,g))
        plan.append([k,x,u,c,low,high,g])
    stats=Counter(groups.values())
    assert sum(stats.values())==3007 and stats['straight']==723
    with (d/'routes.tsv').open('w') as f:
        writer=csv.writer(f,delimiter='\t',lineterminator='\n')
        writer.writerow(['net','lane_x','link_x','spare_x','lower_y','upper_y','kind'])
        writer.writerows(plan)
    direct=0
    drawn=0
    for _,x,u,c,lo,hi,g in plan:
        direct+=HIGH-LOW+abs(x-u)
        drawn+=HIGH-LOW+(abs(c-x)+abs(c-u) if c else abs(x-u))
    info=dict(signals=len(pair),endpoints=2*len(pair),unselected_pins=322,groups=dict(stats),spare_m5_columns=sum(x%48==12 for x in spare),
              spare_m7_columns=sum(x%64==16 for x in spare),
              signal_vias=2*stats['single']+4*len(spare),hpwl_nm=direct,routed_nm=drawn,
              max_offset_nm=max(abs(x-u) for x,u in pair.values()),
              input_sha256={key:hashlib.sha256((d/key).read_bytes()).hexdigest() for key in ['pins.tsv','rails.tsv','routes.tsv']})
    (d/'plan.json').write_text(json.dumps(info,indent=2)+'\n')
    print(info)
if __name__=='__main__':main(Path(sys.argv[1]))
