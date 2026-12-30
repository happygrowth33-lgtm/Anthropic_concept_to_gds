"""Select M7 bridge columns for one-pitch M5 offsets in the two-result-port tile.

Keep all terminals, 34 macros and power geometry fixed. Work in integer nm.
"""
from bisect import bisect_left
from collections import Counter,defaultdict
import csv
import json
from pathlib import Path
import re
import sys

def free(x,columns,space):
    i=bisect_left(columns,x)
    return (not i or x-columns[i-1]>=space) and (i==len(columns) or columns[i]-x>=space)

def assign(directory,span=128):
    assert span in (128,832)
    with (directory/'geometry.tsv').open() as f:
        rows=list(csv.DictReader(f,delimiter='\t'))
    assert len(rows)==34987
    grouped=defaultdict(list)
    static=[]
    for row in rows:
        ax,ay,bx,by,bot,top=(int(row[k]) for k in ('ax','ay','bx','by','upper_edge_a','lower_edge_b'))
        la,lb=row['layer_a'],row['layer_b']
        if la==lb=='M5' and ax!=bx:
            assert abs(ax-bx)==48 and top-bot==1728 and ay==bot-42 and by==top+42
            grouped[bot].append((ax,bx,row['net'].replace('\\',''),ay,by))
        elif 'M7' in (la,lb):
            assert (la==lb and ax==bx) or (la=='M6' and lb=='M7' and row['net'] in ['ck_h','rn_h'])
            static.append((bx,ay,by,80))
    assert sorted(map(len,grouped.values()))==[316,316,632]
    # Reserve the full width of the M7 straps. An M8 rail does not need a
    # keepout unless the special net also has a V7 contact or an M7 strap.
    with (directory/'base.def').open() as f:
        inside=False
        for line in f:
            if line.startswith('SPECIALNETS '):inside=True
            if line.startswith('END SPECIALNETS'):break
            if not inside or ' M7 ' not in line:continue
            x,y=map(int,re.search(r' \( (\d+) (\d+) \)',line).groups())
            if ' M7 0 ' in line:
                if any(k+80<y<k+1648 for k in grouped):static.append((x,y-240,y+240,288))
            else:
                assert ' M7 288 ' in line
                u,v=map(int,re.findall(r' \( (\d+) (\d+) \)',line)[1])
                assert x==u
                static.append((x,min(y,v),max(y,v),288))
    out=[]
    stats={}
    lengths=Counter()
    for bottom,jogs in sorted(grouped.items()):
        assert len({v for x,y,*_ in jogs for v in (x,y)})==2*len(jogs)
        fixed={}
        for space in [80,288]:
            fixed[space]=sorted(x for x,y,z,s in static if y<bottom+1500 and z>bottom+228 and s==space)
        used=[]
        last=[-1000]*4
        occupancy=Counter()
        for ax,bx,name,ay,by in sorted(jogs,key=lambda j:min(j[0:2])):
            mid=(ax+bx)//2
            first=16+64*round((mid-16)/64)
            pivots=[]
            for dx in range(-12,13):
                p=first+dx*64
                if min(abs(p-ax),abs(p-bx))<36:continue
                if not all(free(p,xs,space) for space,xs in fixed.items()):continue
                if not free(p,used,96):continue
                for pair in range(len(last)):
                    if min(p,ax,bx)-last[pair]<112:continue
                    pivots.append((abs(p-mid),pair,p))
            assert pivots,(name,ax,bx,bottom)
            _,i,p=min(pivots)
            last[i]=max(ax,bx,p)
            used.insert(bisect_left(used,p),p)
            # Both layouts keep at least two M6 pitches between the V6
            # cuts. The longer M7 segment replaces 704 nm of narrow M5.
            lo=16+64*round((bottom+384-16)/64)+i*(256 if span==128 else 128)
            hi=lo+span
            assert bottom+300<lo<hi<bottom+1428
            out.append((name,ax,ay,bx,by,lo,p,hi))
            occupancy[i]+=1
            lengths[abs(p-ax)+abs(p-bx)]+=1
        stats[bottom]=dict(pairs=len(jogs),lanes=dict(occupancy),M7_columns=len(used))
    assert len(out)==1264 and len(set(j[0] for j in out))==len(out)
    report=dict(M7_span_nm=span,seams=stats,paths=len(out),M6_length_nm=dict(sorted(lengths.items())),
                M6_sum_nm=sum(k*v for k,v in lengths.items()),new_V6_cuts=2*len(out))
    (directory/'plan.txt').write_text(''.join(' '.join(map(str,j))+'\n' for j in out))
    (directory/'plan.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report)

if __name__=='__main__':
    assign(Path(sys.argv[1]),int(sys.argv[2]) if len(sys.argv)==3 else 128)
