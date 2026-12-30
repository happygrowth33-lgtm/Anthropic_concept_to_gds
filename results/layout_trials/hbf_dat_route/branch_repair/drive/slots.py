"""Compute free placement space and approximate driven length for a local resizing trial."""
from collections import defaultdict
from pathlib import Path
import sys


def space(where):
    rows=[]
    lookup={}
    for line in (where/'rows.tsv').read_text().splitlines():
        name,x,y,u,v,orient=line.split()
        item=(int(x),int(y),int(u),int(v),orient)
        rows.append((name,item))
        lookup[name]=item
    masters={}
    for line in (where/'run.log').read_text().splitlines():
        if not line.startswith('DRIVE '):continue
        _,k,master,orient,x,y,u=line.split()
        masters[k]=master.split('_')[0]
        assert lookup[k]==(int(x),int(y),int(u),int(y)+270,orient)
    length=defaultdict(int)
    taps=defaultdict(set)
    for line in (where/'trees.tsv').read_text().splitlines():
        k,a,b,t,x,y,u,v=line.split()
        x,y,u,v=map(int,[x,y,u,v])
        if t=='1' and a=='M1':taps[k].add((x,y,u,v))
        if a==b:length[k]+=(u-x)+(v-y)-1140
    pilots=defaultdict(dict)
    for line in (where/'pins.tsv').read_text().splitlines():
        name,p,k,x,y,n=line.split()
        pilots[name][p]=(k,int(x),int(y),int(n))
    assert set(masters)==set(pilots)
    slots={}
    for name,master in masters.items():
        x,y,u,v,orient=lookup[name]
        left,right=x-5*54,u+5*54
        for other,(a,b,c,d,_) in rows:
            if b>=v or d<=y or name==other:continue
            if c<=x:left=max(left,c)
            elif a>=u:right=min(right,a)
            else:raise ValueError('overlap '+name)
        k,_,_,n=pilots[name]['Y']
        slots[name]=dict(kind=master,x=x,y=y,x2=u,orient=orient,left=(x-left)//54,right=(right-u)//54,
                         length=length[k],loads=n-1,pins=pilots[name])
    return slots,taps


if __name__=='__main__':
    slots,_=space(Path(sys.argv[1]))
    for name,v in sorted(slots.items(),key=lambda p:-p[1]['length']):
        print(name,v['kind'],v['orient'],v['left'],v['right'],v['length'],v['loads'])
