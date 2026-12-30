"""Assign distinct filler footprints to violating TT data sinks. No layout changes."""
from pathlib import Path
import csv,sys,collections,json,re
from scipy.spatial import cKDTree
def load_floorplan(base,tt):
    terms={a[2]:float(a[4]) for a in map(str.split,tt.read_text().splitlines()) if a[:2]==['OVER','slew']}
    assert len(terms)==3133
    # Match DEF units and ASAP7 RVT LEF widths. Use at most one site group per filler.
    width={'DECAPx4':540,'DECAPx6':756,'DECAPx10':1188}
    cell=re.compile(r'    - (\S+) (\S+) .*?\+ (?:FIXED|PLACED) \( (\d+) (\d+) \) (\S+)')
    connections=re.compile(r'\( (\S+) (\S+) \)')
    positions={}; available=[];signals=[]
    with (base/'6_final.def').open() as f:
     for l in f:
      if l.startswith('UNITS DISTANCE'):assert int(l.split()[3])==1000
      if l.startswith('COMPONENTS '):break
     for l in f:
      if l.startswith('END COMPONENTS'):break
      m=cell.match(l)
      if not m:continue
      name,master,x,y,o=m.groups();x=int(x);y=int(y)
      if name.startswith('FILLER_'):
       w=width.get(master.split('_')[0],0)
       if w>=540 and o in ('N','FS'):
        assert x%54==0 and y%270==0
        available.append((x,y,o,name,master))
      else:positions[name.replace('\\','')]=(x,y,master)
     for l in f:
      if l.startswith('NETS '):break
     for l in f:
      if l.startswith('END NETS'):break
      if not l.startswith('    - ') or '+ USE SIGNAL' not in l:continue
      line=l.replace('\\','')
      pins=connections.findall(line)
      if len(pins)!=2:continue
      for i,(sink,p) in enumerate(pins):
       key=sink+'/'+p; src,out=pins[1-i]
       if key not in terms or out!='Y' or p not in ('A','D') or src not in positions or sink not in positions: continue
       x,y,drv=positions[src];u,v,load=positions[sink]
       if not drv.startswith(('BUF','INV')) or not load.startswith(('BUF','DFF','INV')):continue
       if abs(x-u)+abs(y-v)<100000:continue
       signals.append((terms[key],line.split()[1],key,src,x,y,u,v))
    return terms,available,signals

def main():
    base,tt,dst=map(Path,sys.argv[1:])
    terms,available,signals=load_floorplan(base,tt)
    print('footprints',len(available),'eligible',len(signals),flush=True)
    tree=cKDTree([(r[0]+270,r[1]+135) for r in available])
    occupied=set();plan=[];misses=collections.Counter()
    for slew,net,pin,driver,x,y,u,v in sorted(signals,reverse=True):
     mx=(x+u)/2;my=(y+v)/2;direct=abs(x-u)+abs(y-v)
     options=[]
     for idx in tree.query_ball_point([mx,my],r=14000,p=1):
      if idx in occupied:continue
      a,b,*rest=available[idx];px=a+270;py=b+135
      d1=abs(x-px)+abs(y-py);d2=abs(u-px)+abs(v-py)
      if max(d1,d2)>.63*direct or d1+d2>direct+12000:continue
      cost=max(d1,d2)+(d1+d2-direct)
      options.append((cost,idx,d1,d2))
     if not options:
      misses['no_available_midpoint']+=1;continue
     cost,idx,d1,d2=min(options); occupied.add(idx)
     a,b,o,name,master=available[idx]
     plan.append((driver,pin,net,name,master,a,b,o,slew,direct,d1,d2))
    with (dst/'repeaters.tsv').open('w') as f:
     for r in plan:f.write('\t'.join(map(str,r))+'\n')
    assert len(plan)==len(occupied)==len({r[2] for r in plan}) and len(plan)>100
    item={'TT_violations':len(terms),'long_signal_candidates':len(signals),'unique_sites':len(plan),
     'shortage':dict(misses),'trial_area_um2':round(len(plan)*.54*.27,3),'critical':[r for r in plan if r[1].split('$')[0] in ('ul_d_o[1374]','dl_d_o[913]','dl_d_o[205]')],
     'scope':'Candidate BUFx6f sites within single decap filler footprints. No simultaneous use of a filler. TT violation rank, two-terminal signal nets only, minimum 100 um by cell origin, 14 um midpoint radius, 12 um extra distance limit. No decap, power or timing approval.'}
    (dst/'repeaters.json').write_text(json.dumps(item,indent=2)+'\n')
    print('sites',len(plan),dict(misses),'critical',len(item['critical']))

if __name__ == '__main__':
    main()
