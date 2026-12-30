"""Add three nearby gates on the owed[2] path after the parity move.
Usage: python3 branch.py COORDINATE_DIR PARITY_PATH OUTPUT_TSV
"""
import sys,csv,collections,json
from pathlib import Path
root,parity,out=map(Path,sys.argv[1:])
def read(name):
 with (root/(name+'.tsv')).open() as f:
  r=csv.reader(f,delimiter='\t');next(r)
  yield from r
base={n:(m,o,*map(int,b)) for n,m,s,o,*b in read('cells')}
cells=dict(base);moved=set()
for line in parity.read_text().splitlines():
 n,m,x,y,o,to,a,b,q=line.split()
 assert m==to and n not in moved
 t,i,l,k,r,u=cells[n];assert (m,int(x),int(y),o)==(t,l,k,i)
 cells[n]=m,q,int(a),int(b),int(a)+r-l,int(b)+u-k
 moved.add(n)
assert len(moved)==9
nets=collections.defaultdict(list)
for net,kind,dir,n,m,p,x,y in read('terminals'):
 nets[net].append((n,p,int(x),int(y)))
target=['_25693_','_25694_','_25695_']
touched={k:v for k,v in nets.items() if any(r[0] in target for r in v)}
assert len(touched)==7 and all(r[0] not in moved for v in touched.values() for r in v)
ep,=[p for g in touched.values() for p in g if p[0].startswith('u_sbreg.u_mux.owed') and p[1]=='D']
x0,y0=ep[2:]; columns=collections.defaultdict(list)
for n,(m,o,x,y,u,v) in cells.items():
 if n in target or u<x0-20000 or x>=x0+20000 or v<y0-10000 or y>y0+10000:continue
 for j in range(y//270*270,v,270):columns[j].append((x,u))
slots=[]
for _,a,b,c,d,q,s in read('rows'):
 l,y,r=map(int,[a,b,c])
 if abs(y-y0)>10000 or r<x0-20000 or l>x0+20000: continue
 assert int(s)==54 and int(d)==y+270
 slots.append((l,y,r,q))
rows=[]
for j,n in enumerate(target):
 m,i,x,y,u,v=base[n]
 assert m.startswith(('XNOR2x2_' if j!=2 else 'AND2x2_')) and v-y==270
 X=x0+1458*(2-j);Y=y0+(540 if j==1 else -270)
 candidates=[]
 for l,h,r,q in slots:
  start=max(l,x0-20000);end=min(r,x0+20000)
  for a,b in sorted(columns[h])+[(end,end)]:
   left=l+((start+107-l)//54)*54
   right=l+((min(a,end)-(u-x)-54-l)//54)*54
   if left<=right:
    pos=max(left,min(right,l+round((X-l)/54)*54))
    candidates.append((abs(pos-X)+abs(h-Y),pos,h,q))
   start=max(b,start)
 _,a,b,q=min(candidates)
 assert not any(a<right and a+u-x>left for left,right in columns[b])
 columns[b].append((a,a+u-x))
 cells[n]=m,q,a,b,a+(u-x),b+270
 rows.append([n,m,x,y,i,m,a,b,q])
def hpwl(geom):
 def point(n,p,x,y):
  return (x+geom[n][2]-base[n][2],y+geom[n][3]-base[n][3])
 return sum(max(axis)-min(axis) for v in touched.values() for axis in zip(*(point(*p) for p in v)))
short=hpwl(cells);initial=hpwl(base)
assert short<initial
out.parent.mkdir(exist_ok=True,parents=True)
out.write_text(parity.read_text()+''.join('\t'.join(map(str,r))+'\n' for r in rows))
print('owed[2] estimated total HPWL of seven nets in nm',initial,short)
