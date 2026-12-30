"""Check a 2 um halo around each changed contact and include all of the shifted end."""
from pathlib import Path
from collections import Counter
import sys,json,hashlib
import drc_asap7 as deck
if not __debug__:raise RuntimeError()
w=Path('/work')
gds=w/'probe.gds'
data=json.loads((w/'sites.json').read_text())
before=json.loads((w/'reference.json').read_text())
edits=json.loads((w/'edits.json').read_text())
def digest(path):
 with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
assert digest(gds)==edits['after'] and before['sha256']==edits['before']
deck.start(str(gds))
assert deck.DBU==.00025 and deck.MARGIN==2 and not deck.PLACES and deck.mdrc.E.gds_top()==b'npu_flash_end'
items=[]
old=Counter()
new=Counter()
target=Counter()
for net,entry in data.items():
    for rule,*box in entry['markers']:target[rule,'wires',*box]+=1
assert len(target)==17 and len(before["rows"])==126
for k in range(len(before["rows"])):
 prev=before['rows'][k]
 box=prev['core_nm']
 hits,names,area,inside=deck.window(tuple(4*t for t in box))
 assert not inside and sum(area)>0 and sorted(k for k in names if not k.startswith('ACTIVE.LUP'))==before['rules']
 for markers,stat in [(prev['markers'],old),(hits,new)]:
  stat.update((t,w,*b) for t,w,b,_ in markers)
 items.append(dict(window=k,core_nm=box,previous=prev['markers'],trial=hits,metal_area=area))
assert not target-old and len(before['rules'])==265
def counts(x):return dict(Counter(k[0] for k in x.elements()))
report=dict(scope='R2 + outputs33 + 16 via tests, low metal crop only, 126 windows containing the original 133 low-metal markers',approval=False,global_drc=False,full_connectivity=False,
            after=edits['after'],before=edits['before'],windows=len(items),rules=265,halo_nm=2000,active_lup=False,
            target=counts(target),resolved=counts(target-new),remaining=counts(target&new),
            added=counts(new-old),removed=counts(old-new),rows=items)
print({k:v for k,v in report.items() if k not in ['rows','before','after']})
(w/'comparison.json').write_text(json.dumps(report,indent=1)+'\n')
