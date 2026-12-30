"""Assign separate V6 tracks for one-pitch offsets on the NPU channel seam."""
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from verify_channel import parse_route, unescape


def read_plan(directory):
    text=(directory/'npu_channel_trial.def').read_text()
    section=re.search(r'^NETS\s+(\d+)\s*;(.*?)^END NETS',text,re.M|re.S)
    plans={}
    for part in section[2].split(';'):
        hdr, sep, tail=part.partition('+ ROUTED')
        if not sep:
            continue
        key=unescape(hdr.split()[1])
        vertices=parse_route(key,tail)
        if vertices[0][2]>vertices[-1][2]:
            vertices.reverse()
        plans[key]=vertices
    return plans


def assign(old, out):
    # All x and y are integer nanometres. Hold every M7 jog longer than
    # one pitch on its original track, and every straight wire in place.
    lower=6596624
    clear=104
    fixed5=set()
    rows=defaultdict(list)
    columns=defaultdict(list)
    queue=[]
    final={}
    def add6(y,x1,x2):
        rows[y].append(tuple(sorted((x1,x2))))
    def free6(y,x1,x2):
        a,b=sorted((x1,x2))
        return all(b+clear<=l or a>=u+clear for l,u in rows[y])
    for name, v in old.items():
        layer,x,_=v[0]
        b=v[-1][1]
        if len(v)==2:
            if layer=='M5':
                fixed5.add(x)
            final[name]=(0,0,0)
            continue
        assert len(v)==6 and layer=='M7' and v[1][2]==v[4][2]
        h=v[1][2]
        if abs(x-b)==64:
            queue.append((name,x,b,h))
        else:
            add6(h,x,b)
            final[name]=(h,0,h)
    # Keep the lower leg at or below its old end and the upper leg at or
    # above its old end. This preserves all M7 tip clearances between nets.
    # A 128 nm difference between the two y positions clears both via layers.
    tracks=[lower+128*i for i in range(-2,17)]
    def candidates(x,b,h):
        mid=(x+b)//2
        first=12+round((mid-12)/48)*48
        pivots=sorted((first+i*48 for i in range(-8,9)),key=lambda p:abs(mid-p))
        for p in pivots:
            if p in fixed5 or p<200 or min(abs(p-x),abs(p-b))<20:
                continue
            bottom=[t for t in tracks if t<=h and free6(t,x,p)]
            upper=[t for t in tracks if t>=h and free6(t,b,p)]
            for lo in reversed(bottom):
                for hi in upper:
                    if lo==hi:
                        continue
                    if any(a<hi+112 and c>lo-112 for a,c in columns[p]):
                        continue
                    cost=(abs(x-p)+abs(b-p),hi-lo,abs(hi+lo-2*h),p,lo)
                    yield cost,(lo,p,hi)
    # Use the most constrained local corridors first.
    order=sorted(queue,key=lambda z:(sum(free6(t,z[1],z[2]) for t in tracks),z[1],z[0]))
    failed=[]
    for name,x,b,h in order:
        best=min(candidates(x,b,h),default=None)
        if best is None:
            failed.append((name,x,b,h))
            continue
        lo,p,hi=best[1]
        final[name]=(lo,p,hi)
        add6(lo,x,p)
        add6(hi,p,b)
        columns[p].append((lo,hi))
    if failed:
        print('unassigned',len(failed),failed[:5])
        raise RuntimeError('No nonconflicting route found')
    assert final.keys()==old.keys()
    with out.open('w',newline='') as f:
        for name, v in sorted(old.items()):
            layer,x,y=v[0]
            _,u,w=v[-1]
            f.write(' '.join(map(str,[name,layer,x,y,u,w,*final[name]]))+'\n')
    print('paths',len(final),'bridges',len(queue),'M5 columns',sum(bool(x) for x in columns.values()),
          'M6 tracks',sum(bool(x) for x in rows.values()))


if __name__=='__main__':
    assign(read_plan(Path(sys.argv[1])),Path(sys.argv[2]))
