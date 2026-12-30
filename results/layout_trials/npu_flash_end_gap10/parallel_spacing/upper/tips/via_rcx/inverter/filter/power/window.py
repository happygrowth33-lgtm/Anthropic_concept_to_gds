"""Check all non-latch-up rules in 16 full-width windows across the north power rails."""
from pathlib import Path
import hashlib,os,json,sys
from collections import Counter
import drc_asap7 as deck
if not __debug__:raise RuntimeError()
tag=sys.argv[1]
assert tag in ('before','after')
folder=Path('/work')
info=json.loads((folder/'sample.json').read_text())
source=folder/(tag+'.gds')
with source.open('rb') as f:assert info[tag]==hashlib.file_digest(f,'sha256').hexdigest()
deck.start(str(source))
assert deck.DBU==.00025 and deck.MARGIN==2 and deck.WINDOW==30
assert deck.mdrc.E.gds_top()==b'npu_flash_end' and len(deck.PLACES)==1
# The cropper inflates path ends conservatively. The deck uses the LEF footprint.
# DEF u_adapter at (108432,1257984) nm. LEF SIZE 435.456 BY 86.4 micrometres.
assert deck.PLACES==[((433728,5031936,2175552,5377536),70)],deck.PLACES
xs=[(649728*4*i)//22 for i in range(23)]
top=1346544*4+1
rows=[]
layers=None
for i in range(3,19):
    box=(xs[i],1342500*4,xs[i+1],top)
    assert 84700*4<box[0]-8000 and 565000*4>box[2]+8000
    assert 1340000*4<box[1]-8000 and 1350000*4>box[3]+8000
    hits,names,area,upper=deck.window(box)
    keys=sorted(k for k in names if not k.startswith('ACTIVE.LUP'))
    if layers is None:layers=keys
    assert layers==keys and len(keys)==265 and not upper and all(v>=0 for v in area)
    rows.append(dict(parent=969+i,core_dbu=list(box),markers=hits,metal_area_dbu2=area))
    print('NORTH',tag,i-2,dict(Counter(t for t,w,b,l in hits if w=='power')),flush=True)
result=dict(crop=True,global_drc=False,approved=False,latchup=False,tag=tag,gds_sha256=info[tag],rules=layers,halo_nm=2000,
            dbu_nm=0.25,rows=rows,adapter_box=list(deck.PLACES[0][0]),adapter_id=f"{deck.mdrc.E.gds_mark(deck.OURS['ucie_adapter_wrap'][0]):016x}")
tmp=folder/(tag+'.json.running')
tmp.write_text(json.dumps(result,indent=1)+'\n')
tmp.replace(folder/(tag+'.json'))
print('NORTH_FINISHED',tag,result['adapter_id'],len(rows))
