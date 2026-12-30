"""Read the restricted strip DEF grammar. Reject unsupported wiring and preserve the NDR width."""
from collections import Counter,defaultdict
import re
from inputs import names,nm

HALF={'M4':12,'M5':12,'M6':16,'M7':16}
CROSS={'VIA45':('M4','M5'),'VIA67':('M6','M7'),'sg_bar':('M5','M6')}
TOKEN=re.compile(r'\(\s*(\d+|\*)\s+(\d+|\*)\s*\)|(VIA45|VIA67|sg_bar)')


def layers(m):
    assert m[0] in 'MV' and m[1:].isdigit()
    return 10*int(m[1:])+5*(m[0]=='V')


def wire(body):
    for line in body.splitlines()[1:]:
        header=re.fullmatch(r'\s*(?:\+ ROUTED|NEW) (M[4567])\s+(?:(TAPERRULE sg_wide)\s+)?(.+?)\s*;?',line)
        assert header,line
        l,wide,steps=header.groups()
        assert (not wide or l=='M6') and not TOKEN.sub('',steps).strip(),line
        x=y=None
        for a,b,via in TOKEN.findall(steps):
            if via:
                assert not wide and l in CROSS[via]
                yield (via,(x,y))
                lo,hi=CROSS[via]
                l=hi if l==lo else lo
            else:
                u=x if a=='*' else int(a)
                v=y if b=='*' else int(b)
                assert u is not None and v is not None
                if x is not None:
                    assert (x==u)!=(y==v),line
                    d=80 if wide else HALF[l]
                    yield (l,(min(x,u)-d,min(y,v)-d,max(x,u)+d,max(y,v)+d))
                x,y=u,v


def instances(path):
    with path.open() as f:
        for line in f:
            if line.startswith('COMPONENTS '):break
        for line in f:
            if line.startswith('END COMPONENTS'):return
            t=line.split()
            assert len(t)==11 and t[4]=='FIXED' and t[9] in ('N','FS'),line
            yield names(t[1]),t[2],int(t[6]),int(t[7]),t[9]


def ports(path):
    with path.open() as f:
        for line in f:
            if line.startswith('PINS '):break
        pieces=[]
        for line in f:
            if line.startswith('END PINS'):
                assert not pieces
                return
            t=line.split()
            if t[0]=='-':
                assert t[1]==t[4] and not pieces
                label=names(t[1])
            elif t[1]=='PORT':continue
            elif t[1]=='LAYER':
                pieces.append((t[2],*map(int,(t[4],t[5],t[8],t[9]))))
            elif t[1]=='FIXED':
                assert t[6]=='N' and pieces
                dx,dy=int(t[3]),int(t[4])
                for l,x,y,u,v in pieces:
                    yield label,l,(x+dx,y+dy,u+dx,v+dy)
                pieces.clear()
            else:raise ValueError(line)


def masters(path,tech):
    via={}
    with tech.open() as f:
        for line in f:
            m=re.match(r'^VIA (VIA45|VIA67) Default',line)
            if not m:continue
            labels=[]
            for row in f:
                if row.startswith('END '):break
                t=row.split()
                if t[0]=='LAYER':l=t[1]
                else:
                    assert t[0]=='RECT'
                    labels.append((l,tuple(nm(v) for v in t[1:5])))
            via[m[1]]=labels
    with path.open() as f:
        for line in f:
            if line.startswith('END VIAS'):break
            if ' + RECT ' not in line:continue
            name=line.split()[1]
            labels=[]
            for rect in line.split(' + RECT ')[1:]:
                t=rect.split()
                labels.append((t[0],tuple(map(int,[t[2],t[3],t[6],t[7]]))))
            via[name]=labels
    assert set(via)==set(CROSS)|{f'v7_bars_288_{h}' for h in (260,308,404,452,480)}
    assert all(len(shapes)==(3 if k in CROSS else 6) for k,shapes in via.items())
    return via


def supply(path):
    # Group contiguous placements at each x. Repeated bars have a pitch of 4.32 um.
    rails={}
    spans=defaultdict(list)
    with path.open() as f:
        for line in f:
            if line.startswith('SPECIALNETS '):break
        for line in f:
            if line.startswith('END SPECIALNETS'):break
            if line.startswith('    - '):
                net=line.split()[1]
                assert net in ('VSS','VDD')
                continue
            t=line.split(' + SHAPE STRIPE ')
            assert len(t)==2
            u=t[1].split()
            if ' M8 480' in t[0]:
                assert u[1]=='0' and u[5]=='649728' and u[2]==u[6]
                y=int(u[2])
                assert y not in rails
                rails[y]=net
            else:
                assert ' M7 0' in t[0] and u[4].startswith('v7_bars_')
                x,y=int(u[1]),int(u[2])
                seq=spans[net,u[4],x]
                if seq and seq[-1][0]+4320*seq[-1][1]==y:seq[-1][1]+=1
                else:seq.append([y,1])
    rows=[(net,via,x,y,n) for (net,via,x),runs in sorted(spans.items()) for y,n in runs]
    assert len(rails)==3053 and sum(n for _,_,_,_,n in rows)==412212
    return rails,rows
