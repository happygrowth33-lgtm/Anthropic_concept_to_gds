"""Copy the lower parent M4/M5 routing and via geometry without changing units.
The output is only for the layer-specific experiments. It excludes the macro
interiors, all devices, other layers, and top geometry above the lower strip.
"""
import mmap
from collections import Counter
from pathlib import Path
import struct
import sys
import hashlib
import json

PAIR=struct.Struct('>HH').unpack_from
END=b'\x00\x04\x07\x00'
LIBEND=b'\x00\x04\x04\x00'
TOP='npu_flash_end'
VIAS=('VIA_VIA34','VIA_VIA45','VIA_VIA56','VIA_via5_6_24_288_1_1_58_322')
LIMIT=79760*4

def records(m,p,end):
    while p<end:
        size,r=PAIR(m,p)
        assert size>=4 and size%2==0
        yield p,r,p+size
        p+=size
    assert p==end

def structure(m,name):
    n=name.encode()
    if len(n)%2:n+=b'\0'
    tag=struct.pack('>HH',len(n)+4,0x606)+n
    start=m.find(tag)
    assert start>=28 and m[start-28:start-24]==b'\0\x1c\x05\x02'
    return start-28,start+len(tag)

def elements(m,start):
    p,x=start,len(m)
    mode=layer=data=width=ptype=before=after=attribute=0
    ref=net=None
    transformed=False
    xy=()
    for a,r,b in records(m,p,x):
        if r==0x700:return
        if r in (0x800,0x900,0xa00,0xc00):
            mode=r>>8
            layer=data=width=ptype=before=after=attribute=0
            ref=net=None
            transformed=False
            xy=()
            start=a
        elif r==0xd02:layer=int.from_bytes(m[a+4:b])
        elif r==0x0e02:data=int.from_bytes(m[a+4:b])
        elif r==0x1206:ref=m[a+4:b].rstrip(b'\0').decode()
        elif r==0x2b02:attribute=int.from_bytes(m[a+4:b])
        elif r==0x2c06 and attribute==1:net=m[a+4:b].rstrip(b'\0').decode()
        elif r==0x0f03:width=int.from_bytes(m[a+4:b],signed=True)
        elif r==0x2102:ptype=int.from_bytes(m[a+4:b])
        elif r==0x3003:before=int.from_bytes(m[a+4:b],signed=True)
        elif r==0x3103:after=int.from_bytes(m[a+4:b],signed=True)
        elif r in (0x1a01,0x1c05,0x1b05):transformed=True
        elif r==0x1003 and ((mode==10 and ref in VIAS) or (mode in (8,9) and layer in {40,50})):
            xy=struct.unpack_from('>'+str((b-a-4)//4)+'i',m,a+4)
        elif r==0x1100 and xy:
            if data!=0:continue
            if mode==10:
                assert not transformed and len(xy)==2
                yield start,b,ref,xy,net
            elif mode==8:
                xx,yy=xy[::2],xy[1::2]
                rect=(min(xx),min(yy),max(xx),max(yy))
                assert len(set(xx))==len(set(yy))==2 and len(set(zip(xx,yy)))==4
                yield start,b,layer,rect,net
            else:
                assert mode==9 and len(xy)==4 and ptype in (0,2,4) and width>0 and width%2==0
                x,y,u,v=xy
                h=width//2
                if ptype==2:before=after=h
                if y==v:
                    rect=(x-before,y-h,u+after,y+h) if x<=u else (u-after,y-h,x+before,y+h)
                else:
                    assert x==u
                    rect=(x-h,y-before,x+h,v+after) if y<v else (x-h,v-after,x+h,y+before)
                yield start,b,layer,rect,net

def export(gds,where):
    with gds.open('rb') as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as m, \
         (where/'lower.gds').open('xb') as output, (where/'lower.tsv').open('x') as table:
        top,first=structure(m,TOP)
        for p,r,e in records(m,0,len(m)):
            if r==0x502:
                output.write(m[:p])
                break
        via={}
        for name in VIAS:
            p,q=structure(m,name)
            via[name]=[(n,box) for _,_,n,box,_ in elements(m,q)]
            assert via[name]
            end=next(b for _,r,b in records(m,q,len(m)) if r==0x700)
            output.write(m[p:end])
        output.write(m[top:first])
        counts=Counter()
        def row(n,bb,net,kind):
            assert all(a%4==0 for a in bb),bb
            x,y,u,v=(a//4 for a in bb)
            assert u>x and v>y
            print(n,x,y,u,v,net or '.',kind,sep='\t',file=table)
        for p,q,n,shape,net in elements(m,first):
            if n in VIAS:
                x,y=shape
                if y>LIMIT+4000:continue
                for layer,(l,b,r,t) in via[n]:
                    row(layer,(x+l,y+b,x+r,y+t),net,n)
            else:
                if shape[1]>LIMIT:continue
                row(n,shape,net,'route')
            output.write(m[p:q])
            counts[str(n)]+=1
        output.write(END+LIBEND)
        end=next(b for p,r,b in records(m,len(m)-8,len(m)) if r==0x700)
        assert m[end:]==LIBEND
        print(json.dumps(dict(top=TOP,selected=counts,via=via,units_per_nm=4,limit_nm=LIMIT//4,
              endstr=end-4,size=len(m),sha256=hashlib.sha256(m).hexdigest()),indent=2))
if __name__=='__main__':export(Path(sys.argv[1]),Path(sys.argv[2]))
