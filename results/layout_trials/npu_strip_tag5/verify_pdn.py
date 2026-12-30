"""Audit DEF bar vias between the strip M8 rails and the 15 placed abstracts."""
from bisect import bisect_left, bisect_right
from collections import Counter,defaultdict
import json
from pathlib import Path
import re
import sys


def nm(x):
    return round(float(x)*1000)


def read_refs(folder):
    models={}
    for file in folder.rglob('*.lef'):
        text=file.read_text()
        name=file.stem
        width,height=map(nm,re.search(r'SIZE ([\d.]+) BY ([\d.]+) ;',text).groups())
        pins=[]
        for k in ('VDD','VSS'):
            part=text.split('PIN '+k+'\n')[1].split('END '+k+'\n')[0]
            assert set(re.findall(r'LAYER (\S+) ;',part))=={'M7'}
            for row in re.findall(r'RECT\s+([\d. ]+) ;',part):
                x,y,u,v=map(nm,row.split())
                assert 0<=x<u<=width and 0<=y<v<=height and u-x==288
                pins.append((k,(x+u)//2,y,v))
        assert pins and name not in models
        models[name]=(height,pins)
    assert len(models)==7
    return models


def audit(source, refs, out):
    models=read_refs(refs)
    vertical=defaultdict(list)
    used=Counter()
    rails={}
    bars=set()
    shapes={}
    with source.open() as f:
        for line in f:
            if ' + RECT V7 ' in line:
                parts=line.split()
                bars.add(parts[1])
                assert line.count('+ RECT V7')==4
                a,b,c,d=map(int,re.search(r'RECT M7 \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \)',line).groups())
                assert c==-a==144 and d==-b
                shapes[parts[1]]=d
            if line.startswith('COMPONENTS '):break
        for line in f:
            if line.startswith('END COMPONENTS'):break
            _,inst,cell,_,_,_,x,y,_,orient,_=line.split()
            x,y=int(x),int(y)
            h,pins=models[cell]
            assert orient in ('N','FS')
            for k,u,b,t in pins:
                if orient=='FS': b,t=h-t,h-b
                vertical[x+u].append((y+b,y+t,k,inst))
                used[inst]+=1
        assert len(used)==15
        for line in f:
            if line.startswith('SPECIALNETS '):break
        for line in f:
            if line.startswith('END SPECIALNETS'):break
            if line.startswith('    - '):k=line.split()[1]
            if 'M8 480 ' in line:
                v=re.search(r' \( 0 (\d+) \) \( 649728 (\d+) \)',line)
                assert v and v[1]==v[2]
                y=int(v[1])
                assert y not in rails
                rails[y]=k
    assert len(rails)==3053
    ys=sorted(rails)
    assert min(v-u for u,v in zip(ys,ys[1:]))>=480
    # For each vertical M7 pin, locate the stripes it actually intersects.
    # Store only per-pin via counts and a bitmap of the occupied M8 rows.
    visited={x:0 for x in vertical}
    indices={y:i for i,y in enumerate(ys)}
    hits=Counter()
    counts=Counter()
    expected=Counter()
    rows=set()
    for x,group in vertical.items():
        group.sort()
        assert all(a[1]<=b[0] for a,b in zip(group,group[1:]))
        for b,t,k,i in group:
            for y in ys[bisect_right(ys,b-240):bisect_left(ys,t+240)]:
                if rails[y]==k:expected[min(t,y+240)-max(b,y-240)]+=1
    with source.open() as f:
        for line in f:
            if line.startswith('SPECIALNETS '):break
        for line in f:
            if line.startswith('END SPECIALNETS'):break
            if line.startswith('    - '):
                k=line.split()[1]
                continue
            if 'M8 480 ' in line:continue
            _,metal,w,_,_,_,_,x,y,_,via,*rest=line.split()
            assert metal=='M7' and w=='0' and via in bars
            x,y=int(x),int(y)
            r=shapes[via]
            row=min(ys[max(0,bisect_left(ys,y)-1):bisect_left(ys,y)+1],key=lambda j:abs(j-y))
            assert rails[row]==k and abs(row-y)+r<=240
            pins=[(b,t,s,i) for b,t,s,i in vertical[x] if b<=y-r and y+r<=t]
            assert len(pins)==1 and pins[0][2]==k,(line,pins)
            b,t,s,i=pins[0]
            assert not visited[x] & (1<<indices[row])
            visited[x]|=1<<indices[row]
            hits[x,b,t,s,i]+=1
            rows.add(row)
            counts[k]+=1
    total=sum(counts.values())
    missing=sum(expected.values())-total
    assert missing>=0 and len(hits)==sum(used.values()) and rows==set(ys)
    info={'scope':'strip M8 to abstract M7 via contacts only','macro_instances':len(used),
          'm7_power_rectangles':sum(used.values()),'connected_m7_rectangles':len(hits),
          'minimum_contacts_per_m7':min(hits.values()),'connected_m8_stripes':len(rows),
          'contact_arrays':dict(counts),'mixed_supply_or_duplicate_contacts':0,
          'overlap_height_nm':dict(sorted(expected.items())),'same_net_overlaps_without_array':missing}
    out.write_text(json.dumps(info,indent=2)+'\n')
    print(info)


if __name__=='__main__':
    audit(*map(Path,sys.argv[1:]))
