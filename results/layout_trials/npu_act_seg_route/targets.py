"""Match the unmodified extracted TT slew report to two-terminal signal drivers."""
from pathlib import Path
import csv,collections,re,json,sys
base,tt,dst=map(Path,sys.argv[1:])
fields=tt.read_text().splitlines()
slow={r[2]:{'limit_ps':float(r[3]),'slew_ps':float(r[4])} for r in (l.split() for l in fields) if r[:2]==['OVER','slew']}
assert len(slow)==int(next(l.split()[-1] for l in fields if ' TT slew_violations ' in l))
groups=collections.Counter('buffer input' if re.fullmatch('(wire|place)\\d+/A',k) else ('data D' if k.startswith(('ul_d_o[','dl_d_o[')) else 'other') for k in slow)
print('TT',len(slow),dict(groups),flush=True)
masters={}
counter=collections.Counter();paths={}
pin_re=re.compile(r'\( (\S+) (\S+) \)')
with (base/'6_final.def').open() as f:
 for line in f:
  if line.startswith('COMPONENTS '):break
 for line in f:
  if line.startswith('END COMPONENTS'):break
  if line.startswith('    - '):
   _,inst,m,*rest=line.split()
   masters[inst.replace('\\','')]=m
 for line in f:
  if line.startswith('NETS '):break
 for line in f:
  if line.startswith('END NETS'):break
  if not line.startswith('    - '):continue
  line=line.replace('\\','')
  pins=pin_re.findall(line)
  if len(pins)!=2: continue
  for idx,(obj,p) in enumerate(pins):
   sink=obj+'/'+p
   if sink not in slow:continue
   src,q=pins[1-idx]
   if src not in masters or q!='Y':continue
   master=masters[src]
   counter[master]+=1
   assert src not in paths
   paths[src]=(master,line.split()[1],sink,slow[sink]['slew_ps'])
print('two pin Y drivers',len(paths),counter.most_common(10),flush=True)
selected={n:x for n,x in paths.items() if x[0]=='BUFx3_ASAP7_75t_R'}
assert len(selected)>500
with (dst/'drivers.tsv').open('w') as f:
 for n,record in sorted(selected.items()):
  f.write('\t'.join(str(x) for x in (n,*record))+'\n')
report={'tt_slew_count':len(slow),'sink_groups':dict(groups),'two_pin_driver_counts':dict(counter),'trial_drivers':len(selected),
 'tt_fields':{t[4]:t[5] for t in (l.split() for l in fields) if t[:4]==['SIGNOFF','asap7','npu_act_seg','TT'] and len(t)==6}}
(dst/'drivers.json').write_text(json.dumps(report,indent=2)+'\n')
