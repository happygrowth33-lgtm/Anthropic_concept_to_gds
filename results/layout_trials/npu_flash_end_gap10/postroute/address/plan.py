"""Generate explicit native-DRT segments for isolated metal ECOs on R2."""
from pathlib import Path
from collections import Counter
import sys
class Route:
    def __init__(self,net,x,y):
        self.net=net
        self.x,self.y,self.layer=x,y,1
        self.length=0
        self.ops=[]
    def add(self,*items):
        self.ops.append((self.net,f'M{self.layer}',*items))
    def step(self,to):
        if type(to)==tuple:
            self.add(self.x,self.y,'patch',*to)
        elif to in range(1,8):
            assert abs(to-self.layer)==1
            lo,hi=sorted((self.layer,to))
            self.ops.append((self.net,f'M{lo}',self.x,self.y,'via',f'VIA{lo}{hi}'))
            self.layer=to
        else:
            vert=self.layer%2==1
            x,y=(self.x,to) if vert else (to,self.y)
            gap=abs(x-self.x)+abs(y-self.y)
            assert gap>0
            self.add(min(x,self.x),min(y,self.y),'wire',max(x,self.x),max(y,self.y))
            self.x,self.y=x,y
            self.length+=gap
    def trace(self,seq,end):
        for op in seq:self.step(op)
        assert self.layer==1 and (self.x,self.y)==end
        return self
    def emit(self):
        c=Counter(r[4] for r in self.ops)
        print(self.net,self.length,'nm',dict(c))
        return ''.join('\t'.join(map(str,r))+'\n' for r in self.ops)
patch2=(-23,-9,0,9)
def upper(x=91216,y=1014672):
    assert (x-16)%64==(y-16)%64==0
    return Route('net25178',92529,781335).trace([
        2,patch2,3,781356,4,92412,5,781456,6,92368,7,782992,6,x,7,y,
        6,89936,7,1019984,6,89916,5,(-12,-33,12,0),1020012,4,(0,-12,49,12),
        89901,3,1020105,2,patch2,1],(89901,1020105))
def lower(x=96720,y=626256,via=93900):
    assert (x-16)%64==(y-16)%64==0 and (via-12)%48==0
    return Route('net18464',93717,543825).trace([
        2,patch2,3,543996,4,via,5,544272,6,x,7,y,6,153084,5,629244,
        (-12,23,12,25),4,152289,3,631719,2,152217,3,632259,2,152433,
        3,637281,2,152577,3,641295,2,153081,1],(153081,641295))
def make_plan(variant):
    if variant=='spaced':return [lower(),upper()]
    raise ValueError(variant)
if __name__=='__main__':
    d=Path(sys.argv[2])
    plan=make_plan(sys.argv[1])
    tsv=''.join(r.emit() for r in plan)
    if d.exists():assert tsv==d.read_text()
    else:d.write_text(tsv)
