"""Select short collinear end extensions on the original signal tracks, in nm.

The track model proposes changes. The independent metal deck and the parent
comparison determine the measured results. Preserve power shapes and vias.
"""
from collections import defaultdict,Counter
import csv,json,sys
from pathlib import Path

class Span:
    __slots__=('l','r','net','track','lo','hi')
    def __init__(self,l,r,net,track):
        self.l=self.lo=l
        self.r=self.hi=r
        self.track=track
        self.net=None if net=='.' else net
    def editable(self):
        return self.net is not None and self.net not in {'VDD','VSS','clk','rst_n'} and not self.net.startswith(('clk','cts','rst','clock'))
    def bounds(self,layer):
        return (self.l,self.r) if layer==50 else (self.track-12,self.track+12)

def load(file,layer):
    data=defaultdict(list)
    with file.open() as f:
        for line in f:
            k,*row=line.split()
            if int(k)!=layer:continue
            x,y,u,v=map(int,row[:4])
            if layer==50:x,y,u,v=y,x,v,u
            assert v-y==24 and u>x
            data[y+12].append((x,u,row[4]))
    for y,intervals in data.items():
        out=[]
        for x,u,name in sorted(intervals):
            if not out or x>out[-1].r:
                out.append(Span(x,u,name,y))
            else:
                z=out[-1]
                z.r=z.hi=max(z.r,u)
                if name!='.':
                    assert not z.net or z.net==name,(z.net,name,x,y)
                    z.net=name
        data[y]=out
    return data

def distance(a,b):
    return min(a.r,b.r)-max(a.l,b.l)

def bad(a,b):
    d=abs(a.track-b.track)
    v=distance(a,b)
    if not d:return v>-40
    if d<48:return v>-40
    if d>=120:return False
    return (-40<v<0) or (d==48 and 0<v<44)

def near(a,lines):
    for y in range(a.track-119,a.track+120):
        for b in lines.get(y,()):
            if b.l>=a.r+160:break
            if b.r>a.l-160 and b is not a:yield b

def pairs(lines,layer,ceiling):
    for y,line in sorted(lines.items()):
        if layer==40 and y+12>ceiling:continue
        for offset in range(48,120):
            other=lines.get(y+offset,())
            if not other:continue
            j=0
            for a in line:
                while j<len(other) and other[j].r<=a.l-40:j+=1
                for idx in range(j,len(other)):
                    b=other[idx]
                    if b.l>=a.r+40:break
                    if not bad(a,b):continue
                    if layer==50 and max(a.l,b.l)>=ceiling:continue
                    yield (a,b) if a.l<=b.l else (b,a)

def choose(a,b,lines,layer,ceiling):
    v=distance(a,b)
    if not bad(a,b):return False
    if v>=min(a.r-a.l,b.r-b.l):return False
    need=(44 if abs(b.track-a.track)==48 else 2)-v
    def risky(z,o):
        if not bad(z,o):return False
        if abs(z.track-o.track)!=96 or distance(z,o)>=0:return True
        # An intervening track that spans the gap masks both tips when
        # the rule grows M4 in Y (or M5 in X) by one complete track.
        x=min(z.r,o.r)
        u=max(z.l,o.l)
        return not any(row.l<x and row.r>u for row in lines.get((z.track+o.track)//2,()))
    def options(z,side):
        cost={0:0}
        if not z.editable():return cost
        if layer==40 and z.track+12>ceiling:return cost
        other=list(near(z,lines))
        prior={o for o in other if risky(z,o)}
        original=(z.l,z.r)
        for delta in range(1, min(105,need+50)+1):
            if side==1:z.r=original[1]+delta
            else:z.l=original[0]-delta
            if z.l<0 or z.r>(ceiling if layer==50 else 649728):break
            if z.lo-z.l+z.r-z.hi>105:break
            if any(risky(z,o) for o in other if o not in prior):continue
            cost[delta]=sum(not bad(z,o) for o in prior)
        z.l,z.r=original
        return cost
    ca,cb=options(a,1),options(b,-1)
    pick=None
    for left,good1 in ca.items():
        for right,good2 in cb.items():
            if left+right<need:continue
            score=(int(bool(left))+int(bool(right)),left+right,-good1-good2,abs(left-right),left,right)
            if not pick or score<pick:pick=score
    if pick is None:return False
    a.r+=pick[-2]
    b.l-=pick[-1]
    assert not bad(a,b)
    return True

def matching(a,b,layer,hits):
    if distance(a,b)>0:
        lo,hi=max(a.l,b.l),min(a.r,b.r)
        y=min(a.track,b.track)+12
        return (lo,hi,y) in hits['parallel']
    return (a.r,a.track) in hits['ends'] or (b.l,b.track) in hits['ends']

def marker_index(path,layer):
    hits={'parallel':set(),'ends':set()}
    for code,x,y,u,v in json.loads(path.read_text())['markers']:
        if code[1]!=str(layer//10):continue
        if layer==50:x,y,u,v=y,x,v,u
        assert not (x%4 or y%4 or u%4 or v%4)
        x,y,u,v=x//4,y//4,u//4,v//4
        if code.endswith('.5'):
            hits['parallel'].add((x,u,y))
        elif code.endswith(('.3','.4')):
            for c in range(y-12,v+13):hits['ends'].add((x,c))
        else:raise ValueError(code)
    return hits

def solve(root,ceiling):
    changes=[]
    for layer in (40,50):
        lines=load(root/'lower.tsv',layer)
        hits=marker_index(root/'lower.json',layer)
        pending=[(a,b) for a,b in pairs(lines,layer,ceiling) if matching(a,b,layer,hits)]
        print('BEFORE',layer,len(pending),Counter((abs(a.track-b.track),distance(a,b)>0) for a,b in pending),flush=True)
        for turn in range(4):
            count=0
            for a,b in sorted(pending,key=lambda p:distance(*p)):
                if choose(a,b,lines,layer,ceiling):count+=1
            pending=[(a,b) for a,b in pending if bad(a,b)]
            print('PASS',layer,turn,count,len(pending),flush=True)
            if not count or not pending:break
        for a,b in pending:
            print('REVIEW',layer,distance(a,b),a.net,b.net,a.track,b.track,a.r,b.l)
        for y,line in sorted(lines.items()):
            for z in line:
                if (z.lo,z.hi)==(z.l,z.r):continue
                assert z.editable()
                for end,lo,hi,old in [('left',z.l,z.lo,z.lo),('right',z.hi,z.r,z.hi)]:
                    if hi==lo:continue
                    # Place the overlap entirely within an existing conductor.
                    l,r=(lo,min(hi+44,z.hi)) if end=='left' else (max(lo-44,z.lo),hi)
                    rect=[l,y-12,r,y+12]
                    if layer==50:rect=[rect[i] for i in (1,0,3,2)]
                    changes.append(dict(layer=layer,net=z.net,side=end,old_end=old,
                                        track=y,extension=hi-lo,box=rect,old=[z.lo,z.hi]))
        del lines
    return changes

if __name__=='__main__':
    path=Path(sys.argv[1])
    plan=solve(path,int(sys.argv[2]))
    print('EXTENSIONS',len(plan),'NETS',len({v['net'] for v in plan}),'NM',sum(v['extension'] for v in plan))
    with open(sys.argv[3],'x') as f:json.dump(plan,f,indent=1)
