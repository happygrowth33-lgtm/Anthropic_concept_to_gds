"""Prepare a separate ECO from the signed-off ODB. Keep the parent read-only."""
from pathlib import Path
import os,collections
a=Path(os.environ['a']); w=a/'weight';w.mkdir(exist_ok=True)
s=Path('flow/eco.tcl').read_text()
# Split sinks by physical cluster. Include the near end of the same branch too.
choices={
 'net2632':(70,29,'6f',lambda x,y:x>80),
 'net11988':(38,30,'6f',lambda x,y:y<31),
 'net13101':(101,49,'6f',lambda x,y:True),
 'net13099':(108,53,'6f',lambda x,y:True),
 'net12951':(89,68,'6f',lambda x,y:x<80),
 'net13505':(118,34,'6f',lambda x,y:x>119),
 'net11767':(96,52,'6f',lambda x,y:x<80),
 'net12773':(79,49,'6f',lambda x,y:x>80),
 'net13126':(37,28,'6f',lambda x,y:y<23 and x>25),
 'net12908':(80,61,'6f',lambda x,y:y>64)}
pins=collections.defaultdict(list);affected=0;masters={}
for line in (a/'weight_stage_ctl.drivers').read_text().splitlines():
 k=line.split()
 if k[0]=='DRIVE':
  masters[k[1]]=(k[2],k[3],int(k[7]))
 if k[0]!='SINK':continue
 if choices[k[1]][-1](int(k[5])/1000,int(k[6])/1000):pins[k[1]].append(k[2]);affected+=int(k[3])
assert affected==49 and len(pins)==10
config=[]
for name,(x,y,size,_) in choices.items():
 inst,master,n=masters[name]
 config.append('  {'+' '.join([name,inst,master,str(n),str(x*1000),str(y*1000),'BUFx'+size+'_ASAP7_75t_R','{'+' '.join(pins[name])+'}'])+'}')
(a/'weight_plan.tcl').write_text('set fixes {\n'+'\n'.join(config)+'\n}\n')
prefix=s[s.index('set block '):s.index('proc worst')].replace('set r /work/','set r /tmp/input/').replace('; read_spef $r/6_final.spef','')
prefix+='\nset r /work/results/asap7/weight_stage_ctl/base\nset db_block [ord::get_db_block];set dbu [$db_block getDbUnitsPerMicron];set cut {};set clk_min M2;set n 0\n'
prefix+=s[s.index('remove_fillers'):s.index('set cells {HB')] if 'set cells {HB' in s else s[s.index('remove_fillers'):s.index('foreach e $todo')]
post=s[s.index('global_connect\n'):]
script=prefix+'\nsource /tmp/trial/weight_plan.tcl\n'+(a/'weight_change.tcl').read_text()+'\n'+post
(a/'weight.tcl').write_text(script)
print('split clusters',[(k,len(v)) for k,v in pins.items()])
