"""Compare the original parity cone with sizing-only and coordinate-only trials.
Usage: python3 plan.py <stage-cone> <stage-mode>/changes.tsv <move|size|both>
Uses only existing rows and changes no connections. All geometry is in DBU (nm).
"""
import csv, json, statistics, sys
from collections import defaultdict
from pathlib import Path
src,dst=map(Path,sys.argv[1:3]);mode=sys.argv[3]
assert mode in ('move','size','both')
def rows(file):
 with (src/(file+'.tsv')).open() as f:
  yield from list(csv.reader(f,delimiter='\t'))[1:]
chain=['_%d_'%i for i in range(25671,25680)]
cells={}
for name,mast,s,o,*b in rows('cells'): cells[name]=(mast,s,o,*map(int,b))
nets=defaultdict(list)
for net,typ,io,name,master,pin,x,y in rows('terminals'):
 nets[net].append((name,int(x),int(y),io,pin))
touch={n:v for n,v in nets.items() if any(p[0] in chain for p in v)}
assert len(touch)==19,(len(touch),sorted(touch))
for i,c in enumerate(chain):
 mast,s,o,x,y,r,t=cells[c]
 allowed=(['XOR2x1','XOR2x2'] if i<3 else (['AND2x4'] if i==7 else ['XNOR2x1','XNOR2x2']))
 assert s=='PLACED' and mast.split('_')[0] in allowed and mast.endswith('_ASAP7_75t_R')
 assert (r-x,t-y)==((540 if i==7 else (594 if '2x2_' in mast else 648)),270)
 assert sum(p[0]==c for v in touch.values() for p in v)==3
# Anchor near two inputs to the chain and the register it feeds. Weight that register
# twice. Other inputs are included in the measured wire cost, never disconnected.
anchors=[p[1:3] for v in touch.values() for p in v if p[0] in ('_16469_','_25670_','_25583_','_17417_')]
out_pin,=[p[1:3] for v in touch.values() for p in v if p[0].startswith('u_sbreg.u_mux.t_par') and p[-1]=='D']
assert len(anchors)==4
cx,cy=[int(statistics.median(axis)) for axis in zip(*(anchors+[out_pin]*2))]
nearby=[(int(x),int(y),int(r),o) for _,x,y,r,t,o,pitch in rows('rows') if abs(int(y)-cy)<=12000 and int(x)<cx+20000 and int(r)>cx-20000 and int(pitch)==54 and int(t)-int(y)==270]
assert nearby and all(o in ['R0','MX'] for x,y,r,o in nearby)
occ=defaultdict(list)
for c,(m,s,o,x,y,r,t) in cells.items():
 if c in chain or r<cx-20000 or x>cx+20000 or t<=cy-12500 or y>=cy+12500:continue
 for left,bottom,right,orient in nearby:
  if bottom<t and bottom+270>y:occ[bottom].append((x,r))
def nearest(tx,ty,w):
 best=None
 for l,b,r,o in nearby:
  if best and abs(ty-b)>best[0]: continue
  start=max(l,cx-20000);end=min(r,cx+20000)
  for lo,hi in sorted(occ[b])+[(end,end)]:
   # Leave one empty site to each side when moving the cone.
   x0=l+((start+54-l+53)//54)*54
   x1=l+((min(lo,end)-54-w-l)//54)*54
   if x0<=x1:
    x=max(x0,min(x1,l+round((tx-l)/54)*54))
    pick=(abs(tx-x)+abs(ty-b),x,b,o)
    if best is None or pick<best:best=pick
   start=max(start,hi)
 assert best is not None
 _,x,y,o=best
 assert not any(x<r and x+w>l for l,r in occ[y])
 occ[y].append((x,x+w))
 return x,y,o
plan={}
for i,c in enumerate(chain):
 m,s,o,x,y,r,t=cells[c]
 new=m.replace('2x1_','2x2_') if mode in ('size','both') else m
 w=594 if new!=m else r-x
 if mode in ('move','both'):
  # The two inputs of the first join are on different rows. The last cell
  # is placed towards the registered endpoint. The original path is preserved.
  tx=cx+(3-max(i-1,0))*1350
  ty=cy+(270 if i%2 else -270)+(1080 if i==0 else 0)
  nx,ny,no=nearest(tx,ty,w)
 else:nx,ny,no=x,y,o
 if (m,x,y,o)!=(new,nx,ny,no):plan[c]=(m,x,y,o,new,nx,ny,no)
def lengths(moved):
 def pos(p):
  c,x,y,_,_=p
  if not moved or c not in plan:return x,y
  _,ox,oy,_,_,nx,ny,_=plan[c]
  return x+nx-ox,y+ny-oy
 return {n:sum(max(axis)-min(axis) for axis in zip(*(pos(p) for p in v))) for n,v in touch.items()}
orig,trial=lengths(False),lengths(True)
internal={n for n,v in touch.items() if all(p[0] in chain for p in v)}
assert len(internal)==8
summary={'stage':src.name,'mode':mode,'changes':len(plan),'anchor_nm':[cx,cy],
 'estimated_nm_before_after':{key:[sum(a[n] for n in group) for a in [orig,trial]] for key,group in [('total_19',touch),('internal_8',internal)]},
 'note':'Translation-only pin estimates. Re-read actual terminals for final HPWL after orientation or sizing changes.'}
if mode!='size':assert sum(trial.values())<sum(orig.values())
dst.parent.mkdir(exist_ok=True,parents=True)
dst.write_text(''.join('\t'.join(map(str,(name,*args)))+'\n' for name,args in plan.items()))
dst.with_suffix('.json').write_text(json.dumps(summary,indent=2)+'\n')
print(summary)
