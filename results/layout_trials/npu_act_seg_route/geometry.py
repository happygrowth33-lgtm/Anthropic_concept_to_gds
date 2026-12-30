"""Retain DEF coordinates for a plot that can be reproduced without the layout database."""
import json,re,sys,csv
from pathlib import Path
base,dst=map(Path,sys.argv[1:])
s=json.loads((dst/'stats.json').read_text())
t=next(r for r in s['worst_slew_examples'] if r['net']=='net70663')
route=re.compile(r'(?:ROUTED|NEW) (M\d+) \( (\d+) (\d+)(?: -?\d+)? \) \( ([*\d]+) ([*\d]+)(?: -?\d+)? \)')
pads=[];tracks=[];active=False
with (base/'6_final.def').open() as f:
 for line in f:
  if ' ram2p_1024x72 ' in line and '+ FIXED' in line:
   p=re.search(r'FIXED \( (\d+) (\d+) \)',line)
   pads.append([int(p[1]),int(p[2])])
  if line.startswith('    - net70663 '):active=True
  elif active:
   if line.startswith('    - ') or line.startswith('END NETS'):break
   p=route.search(line)
   if not p: continue
   layer,x,y,u,v=p.groups()
   tracks.append([layer,int(x),int(y),int(x if u=='*' else u),int(y if v=='*' else v)])
assert len(pads)==32 and sum(abs(x-u)+abs(y-v) for _,x,y,u,v in tracks)==round(t['route_um']*1000)
slot=next(r for r in csv.reader((dst/'repeaters.tsv').open(),delimiter='\t') if r[2]=='net70663')
data=dict(sram_locs_nm=pads,route_nm=tracks,candidate_nm=list(map(int,slot[5:7])),target=t)
(dst/'geometry.json').write_text(json.dumps(data,indent=1)+'\n')
print(len(tracks),'segments',len(pads),'macros')
