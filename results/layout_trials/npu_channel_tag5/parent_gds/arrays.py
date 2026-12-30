"""Fold repeated V8 placements into exact AREFs. All imported geometry comes from the DEF."""
from pathlib import Path
from collections import Counter, defaultdict
import hashlib
import json
import re
import sys

INPUT='067943d6413f669f130d61c29c926f57c2f33ae295a8f9b81238da4b95f909a8'
VIA='via8_9_'
LINE=re.compile(r'\s*(?:\+ ROUTED|NEW) M8 0 \+ SHAPE STRIPE \( (\d+) (\d+) \) (via8_9_\S+)\s*$')


def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def ranges(nums,step):
    vals=sorted(nums)
    low=last=vals[0]
    for v in vals[1:]:
        if v-last!=step:
            yield low,(last-low)//step+1
            low=v
        last=v
    yield low,(last-low)//step+1


def compact(source,dest):
    assert source.resolve()!=dest.resolve() and sha(source)==INPUT
    kept={}
    groups=defaultdict(lambda:defaultdict(set))
    active=False
    counts=Counter()
    with source.open() as f,dest.open('w') as out:
        for line in f:
            if line.startswith('SPECIALNETS '):active=True
            if line.startswith('END SPECIALNETS'):active=False
            if active and line.startswith('    - '):
                supply=line.split()[1]
                assert supply in ('VDD','VSS')
            if active and VIA in line:
                m=LINE.fullmatch(line)
                assert m,line
                x,y,v=int(m[1]),int(m[2]),m[3]
                assert v in [VIA+'1530_480_5_16_97_97',VIA+'1600_480_5_17_97_97']
                # Keep one of each type per net to let KLayout build the masters.
                key=supply,v
                ys=groups[key][x]
                assert y not in ys
                ys.add(y)
                counts[supply]+=1
                if key in kept:continue
                kept[key]=[x,y]
            out.write(line)
    assert counts=={'VDD':198396,'VSS':198612}
    arrays=[]
    for (supply,name),cols in sorted(groups.items()):
        inv=defaultdict(list)
        for x,ys in cols.items():
            for first,num in ranges(ys,4320):inv[first,num].append(x)
        for (first,num),xs in sorted(inv.items()):
            for start,nx in ranges(xs,6000):
                arrays.append(dict(supply=supply,master='VIA_'+name,x=start,y=first,nx=nx,ny=num,dx=6000,dy=4320))
                for i in range(nx):
                    for j in range(num):cols[start+6000*i].remove(first+4320*j)
        assert not any(cols.values())
    assert sum(r['nx']*r['ny'] for r in arrays)==397008
    return dict(def_sha256=INPUT,reduced_sha256=sha(dest),grid_nm=1,
                samples=[dict(supply=k[0],master='VIA_'+k[1],x=x,y=y) for k,(x,y) in sorted(kept.items())],
                total_arrays=dict(counts),references=arrays)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    folder=Path(sys.argv[2])
    result=compact(Path(sys.argv[1]),folder/'templates.def')
    (folder/'arrays.json').write_text(json.dumps(result,indent=2)+'\n')
    print('V8 locations verified',result['total_arrays'],'AREF',len(result['references']))
