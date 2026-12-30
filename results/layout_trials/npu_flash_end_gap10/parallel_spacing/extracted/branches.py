"""Construct contained centerline stubs for *paired sensitivity only*.
Check their entire footprint against the original routed GDS track spans
plus the exact C3 rectangle edits. Neither variant changes the release DEF.
"""
from collections import defaultdict,Counter
from pathlib import Path
import json,sys,csv
from paths import TRIMS,digest
if not __debug__:raise ValueError("Assertions required")

def main(band,full,work,dest):
    cuts=json.load(open(band/'limited.json'))
    anchors=json.load(open(full/'anchors.json'))
    nets=json.load(open(work/'edits.json'))['edits']
    assert len(cuts)==len(anchors)==511
    bykey={(o['net'],tuple(o['box'])):o for o in anchors}
    plans=[]
    for o in cuts:
        rec=bykey[o['net'],tuple(o['box'])]
        k=o['layer']
        t=o['track']
        a,c=rec['anchor'][::1 if k==40 else -1]
        assert k in (40,50) and c==t and k==rec['layer']
        u=o['old_end']
        v=u+o['extension']*(1 if o['side']=='right' else -1)
        b=o['box'] if k==40 else [o['box'][i] for i in (1,0,3,2)]
        assert (u-a)*(v-u)>0 and abs(u-a)==rec['distance']
        assert (t-12,t+12)==(b[1],b[3]) and b[0]<=min(u,v)<max(u,v)<=b[2]
        plans.append((o['net'],k,t,a,u,v))
    plans.extend((n,40,t,a,a+53,a+52) for n,a,t in TRIMS)
    tracks=defaultdict(list)
    wanted={(k,t) for n,k,t,*_ in plans}
    with (band/'lower.tsv').open() as stream:
        for row in csv.reader(stream,delimiter='\t'):
            k,x,y,j,h=map(int,row[:5])
            if k==50:x,y,j,h=y,x,h,j
            if (k,y+12) not in wanted:continue
            assert h-y==24
            tracks[k,y+12].append((x,j,row[5]))
    rows=[]
    groups=defaultdict(list)
    for n,k,t,a,u,v in plans:
        l,r=sorted((a,u))
        end=l
        for x,j,name in sorted(tracks[k,t]):
            if j<=l or x>=r:continue
            assert x<=end and name in {n,'.'},(n,k,t,l,r,name,x,j,end)
            end=max(end,j)
        assert end>=r,(n,k,t,l,r,end)
        groups[k,t].append((min(a,u,v),max(a,u,v),n))
        args=(nets[n]['raw'],n,nets[n]['use'],f'M{k//10}',t,a,u,v)
        rows.append('\t'.join(map(str,args)))
    for items in groups.values():
        items.sort()
        for x,y in zip(items,items[1:]):
            assert x[1]<=y[0],(x,y)
    assert {p[0] for p in plans}==set(nets) and len(rows)==513
    (dest/'tips.tsv').write_text('\n'.join(rows)+'\n')
    info=dict(sites=len(plans),nets=len(nets),control_nm=sum(abs(a-u) for n,k,t,a,u,v in plans),
              modified_nm=sum(abs(a-v) for n,k,t,a,u,v in plans),
              clock_delta_nm=sum(abs(a-v)-abs(a-u) for n,k,t,a,u,v in plans if nets[n]['use']=='CLOCK'),
              source={p.name:digest(p) for p in [band/'lower.tsv',band/'limited.json',full/'anchors.json',dest/'tips.tsv']})
    assert info['modified_nm']-info['control_nm']==18276 and info['clock_delta_nm']==92
    print('Contained, distinct tips:',info['sites'],info['control_nm'],info['modified_nm'])
    (dest/'tips.json').write_text(json.dumps(info,indent=1)+'\n')
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
