"""Project upper FLASH top-cell wires on M4/M5; omit all child interiors.
Keep the two-micron verification halo below the first checked window.
"""
from pathlib import Path
import sys, mmap, hashlib, json
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from slice import structure, records, elements, TOP, VIAS, END, LIBEND

def main(source,where):
    floor=1096000
    cutoff=(floor-2120)*4
    with source.open('rb') as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as m, \
         (where/'upper.gds').open('xb') as out, (where/'upper.tsv').open('x') as t:
        top,first=structure(m,TOP)
        for p,r,e in records(m,0,len(m)):
            if r==0x502:
                out.write(m[:p])
                break
        via={}
        for name in VIAS:
            p,q=structure(m,name)
            via[name]=[(n,box) for _,_,n,box,_ in elements(m,q)]
            assert via[name]
            end=next(b for _,r,b in records(m,q,len(m)) if r==0x700)
            out.write(m[p:end])
        out.write(m[top:first])
        count=Counter()
        def row(n,box,net,kind):
            assert all(v%4==0 for v in box)
            x,y,u,v=(v//4 for v in box)
            assert x<u and y<v
            print(n,x,y,u,v,net or '.',kind,sep='\t',file=t)
        for p,q,n,shape,net in elements(m,first):
            if n in VIAS:
                x,y=shape
                if y<cutoff-4000:continue
                for layer,(l,b,r,h) in via[n]:
                    row(layer,(x+l,y+b,x+r,y+h),net,n)
            else:
                if shape[3]<cutoff:continue
                row(n,shape,net,'route')
            out.write(m[p:q])
            count[str(n)]+=1
        out.write(END+LIBEND)
        info=dict(sha=hashlib.sha256(m).hexdigest(),limit_nm=floor,include_nm=cutoff//4,counts=count)
        assert m[-8:]==END+LIBEND
    (where/'source.json').write_text(json.dumps(info,indent=2)+'\n')
    print(info)
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
