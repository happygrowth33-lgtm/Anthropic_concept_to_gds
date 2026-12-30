"""Measure physical paths of the two data buses ending at register D pins.
Uses unmodified OpenROAD DEF and SPEF, including routed detours and all layers.
"""
from pathlib import Path
import re,sys,csv,statistics,json,collections
base,output=map(Path,sys.argv[1:3]);output.mkdir(exist_ok=True,parents=True)
cell=re.compile(r'    - (\S+) (\S+) .*?\+ (?:PLACED|FIXED) \( (\d+) (\d+) \)')
tip=re.compile(r'\( ([ud]l_d_o\[\d+\]\$_DFFE_PP_) D \)')
pins=re.compile(r'\( (\S+) (\S+) \)')
route=re.compile(r'(?:ROUTED|NEW) (M\d+) \( (\d+) (\d+)(?: -?\d+)? \) \( ([*\d]+) ([*\d]+)(?: -?\d+)? \)')
via=re.compile(r'(?:ROUTED|NEW) (M\d+) \( (\d+) (\d+)(?: -?\d+)? \) (\S+)')
scale=None; instances={}; paths={}; net=None; other=[];found=0;skips=[]
with (base/'6_final.def').open() as f:
 for line in f:
  if line.startswith('UNITS DISTANCE MICRONS'):scale=int(line.split()[3]);assert scale==1000
  if line.startswith('COMPONENTS '):break
 for line in f:
  if line.startswith('END COMPONENTS'):break
  m=cell.match(line)
  if m:instances[m[1].replace('\\','')]=(m[2],int(m[3]),int(m[4]))
 for line in f:
  if line.startswith('NETS '):break
 for line in f:
  if line.startswith('END NETS'):break
  if line.startswith('    - '):
   net=None
   if 'l_d_o' not in line:continue
   header=line.replace('\\','')
   q=tip.search(header)
   if not q:continue
   found+=1
   pp=pins.findall(header)
   if len(pp)!=2 or any(t[0] not in instances for t in pp):
    other.append(header.split()[1]); continue
   sink=q[1]; driver=next(t[0] for t in pp if t[0]!=sink)
   net=header.split()[1]
   assert net not in paths
   paths[net]=dict(endpoint=sink.split('$')[0],net=net,driver=driver,cell=instances[driver][0],
                    src_nm=instances[driver][1:],dst_nm=instances[sink][1:],layers_nm=collections.Counter(),vias=0)
  elif net:
   m=route.search(line)
   if m:
    layer,x,y,xx,yy=m.groups()
    dx=0 if xx=='*' else abs(int(xx)-int(x))
    dy=0 if yy=='*' else abs(int(yy)-int(y))
    assert dx*dy==0
    paths[net]['layers_nm'][layer]+=dx+dy
   elif via.search(line):paths[net]['vias']+=1
   elif line.strip() not in (';',''):skips.append(line.strip())
print('cells',len(instances),'endpoints',found,'pairs',len(paths),'other',len(other),'unparsed',len(skips),skips[:1],flush=True)
assert len(paths)>500 and not skips
by_id={}; current=None; res=False
with (base/'6_final.spef').open() as f:
 for line in f:
  if line.startswith('*C_UNIT'):assert line.split()[1:]==['1','PF']
  if line.startswith('*R_UNIT'):assert line.split()[1:]==['1','OHM']
  if line.startswith('*NAME_MAP'):break
 for line in f:
  if line.startswith(('*PORTS','*D_NET')):break
  a=line.split()
  if len(a)==2 and a[1] in paths:by_id[a[0]]=a[1]
 for line in f:
  if line.startswith('*D_NET'):
   _,tag,cap=line.split()[:3];current=by_id.get(tag);res=False
   if current:
    paths[current]['extracted_fF']=float(cap)*1000
    paths[current]['res_sum_ohm']=0.0
  elif current:
   if line.startswith('*RES'):res=True
   elif line.startswith('*END'):current=None
   elif res and line.strip():paths[current]['res_sum_ohm']+=float(line.split()[-1])
for rec in paths.values():
 rec['route_um']=sum(rec['layers_nm'].values())/scale
 rec['origin_distance_um']=sum(abs(i-j) for i,j in zip(rec['src_nm'],rec['dst_nm']))/scale
 rec['excess_um']=round(rec['route_um']-rec['origin_distance_um'],3)
 rec['extracted_fF']=round(rec['extracted_fF'],4)
 rec['res_sum_ohm']=round(rec['res_sum_ohm'],2)
assert 'net70663' in paths and paths['net70663']['endpoint']=='dl_d_o[913]'
ordered=sorted(paths.values(),key=lambda r:-r['excess_um'])
slopes=[r for r in ordered if r['endpoint'] in ('ul_d_o[1374]','dl_d_o[913]','dl_d_o[205]')]
data={'scope':'Two-terminal register D nets. Length is the sum of routed DEF centrelines. Manhattan comparison uses placement origins, not pin centres. Resistance sum is over SPEF resistors, not an effective resistance.',
      'found':found,'analyzed':len(paths),'skipped_branched_or_port':len(other),'bus':{},'worst_slew_examples':slopes}
for bus in ['ul','dl']:
 items=[r for r in ordered if r['endpoint'].startswith(bus)]
 data['bus'][bus]=dict(count=len(items),excess_gt_100um=sum(r['excess_um']>100 for r in items),
                      median_um=round(statistics.median(r['route_um'] for r in items),3),max_um=max(r['route_um'] for r in items))
 print(bus,data['bus'][bus])
for r in slopes:print(r['endpoint'],r['route_um'],r['origin_distance_um'],r['extracted_fF'])
(output/'stats.json').write_text(json.dumps(data,indent=2)+'\n')
with (output/'endpoint_wires.csv').open('w',newline='') as f:
 fields=['endpoint','net','driver','cell','origin_distance_um','route_um','excess_um','vias','extracted_fF','res_sum_ohm']
 layers=sorted(set(k for r in ordered for k in r['layers_nm']))
 w=csv.writer(f);w.writerow(fields+[k+'_um' for k in layers])
 for r in ordered:w.writerow([r[k] for k in fields]+[r['layers_nm'][l]/scale for l in layers])
