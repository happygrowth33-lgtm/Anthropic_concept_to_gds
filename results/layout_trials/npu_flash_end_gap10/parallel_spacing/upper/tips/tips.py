"""Enumerate surplus end metal or track extension options without moving vias."""
from pathlib import Path
from collections import defaultdict,Counter
import re,csv,json,sys
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent),str(HERE.parents[1])]
from solve import clear
from overlay_top import record
import struct
if not __debug__:raise ValueError('Assertions required')
def box(layer,t,l,r):
    return [l,t-12,r,t+12] if layer==40 else [t-12,l,t+12,r]
def axes(layer,b):
    x,y,r,t=b
    if layer==50:x,y,r,t=y,x,t,r
    assert t-y==24
    return (y+12,x,r)
def cells(row):
    return (row['net'],row['layer'],*row['box'])
def draw(name,layer,rect):
    x,y,r,t=rect
    xy=struct.pack('>10i',*(v*4 for v in [x,y,x,t,r,t,r,y,x,y]))
    return b''.join([record(0x800),record(0xd02,struct.pack('>H',layer)),record(0xe02,b'\0\0'),
        record(0x1003,xy),record(0x2b02,b'\0\1'),record(0x2c06,name.encode()),record(0x1100)])
def load(folder,measured):
    targets=[]
    bytrack=defaultdict(list)
    for i,v in enumerate(csv.DictReader((measured/'remaining.csv').open()),1):
        k=int(v['layer'][1])*10
        p=dict(id=i,layer=k,overlap=int(v['parallel_overlap_nm']))
        for side in 'ab':
            n=v['net_'+side];typ=v['use_'+side];t=int(v['track_'+side+'_nm']);a=int(v['tip_'+side+'_nm'])
            p[side]=dict(net=n,kind=typ,track=t,tip=a)
            bytrack[k,t].append((n,a))
        targets.append(p)
    assert len(targets)==31
    geom=defaultdict(list)
    for row in (folder/'reload/upper.tsv').open():
        l,x,y,u,v,n,kind=row.split()
        k=int(l)
        b=list(map(int,[x,y,u,v]))
        t,a,c=axes(k,b)
        if (k,t) not in bytrack:continue
        if any(c>=pt-500 and a<=pt+500 for _,pt in bytrack[k,t]):
            geom[k,t].append((a,c,n,kind))
    rects=defaultdict(list)
    names={v[0] for terms in bytrack.values() for v in terms}
    nets=False
    selected=False
    for row in (folder/'full/6_final.def').open():
        if row.startswith('NETS '):nets=True
        if not nets:continue
        if row.startswith('END NETS'):break
        if row.startswith('    - '):
            n=row.split()[1].replace('\\','')
            selected=n in names
        if not selected or ' RECT ' not in row:continue
        m=re.search(r'M([45]) \( (\d+) (\d+) \) RECT \( (-?\d+) (-?\d+) (-?\d+) (-?\d+) \)',row)
        if not m:continue
        layer,x,y,l,b,r,t=map(int,m.groups())
        bb=[x+l,y+b,x+r,y+t]
        rects[n,layer*10,*bb].append((x,y))
    return targets,geom,rects

def proposals(folder,measured,dest):
    pairs,geom,rects=load(folder,measured)
    for p in pairs:
        k=p['layer'];overlap=p['overlap']
        for side in 'ab':
            end=p[side];d=1 if side=='a' else -1
            key=end['net'];t=end['track'];e=end['tip']
            shapes=geom[k,t]
            tips=[s for s in shapes if (s[1] if d>0 else s[0])==e]
            a=c=e
            while True:
                before=(a,c)
                for x,r,n,typ in shapes:
                    if r<a or x>c:continue
                    assert n in {'.',key},(key,n)
                    a=min(a,x);c=max(c,r)
                if before==(a,c):break
            assert (c if d==1 else a)==e
            end['span']=[a,c]
            if end['kind'] not in ('CLOCK','SIGNAL'):continue
            if overlap>0:
                distance=44-overlap
                delta=box(k,t,*sorted((e,e+d*distance)))
                footprint=box(k,t,*sorted((e-d*min(44,c-a),e+d*distance)))
                if clear(delta):
                    end['extra']=dict(net=key,layer=k,box=footprint,extension=distance,delta=delta,
                        track=t,old_end=e,side=('right' if d>0 else 'left'),old=[a,c])
            trim=overlap if overlap>0 else 40+overlap
            if c-a-trim<84 or len(tips)!=1 or trim<=0:continue
            x,r,n,typ=tips[0]
            if n!=key or typ!='route' or r-x<=trim:continue
            new=e-d*trim
            delta=box(k,t,*sorted((new,e)))
            if not clear(delta):continue
            original=box(k,t,x,r)
            reduced=box(k,t,x,new) if d==1 else box(k,t,new,r)
            anchors=rects.get((n,k,*original),[])
            if len(anchors)!=1:continue
            if not all(min(right,delta[2 if k==40 else 3])<=max(left,delta[0 if k==40 else 1])
                       for left,right,name,kind in shapes if (left,right,name,kind)!=tips[0]):continue
            end['trim']=dict(net=key,layer=k,box=original,reduced=reduced,trim=trim,delta=delta,anchor=anchors[0])
    (dest/'possible.json').write_text(json.dumps(pairs,indent=1)+'\n')
    for p in pairs:
        print(p['id'],*(('R' if 'trim' in p[s] else '.')+('E' if 'extra' in p[s] else '.')+str(p[s]['span'][1]-p[s]['span'][0]) for s in 'ab'))
if __name__=='__main__':proposals(*map(Path,sys.argv[1:]))
