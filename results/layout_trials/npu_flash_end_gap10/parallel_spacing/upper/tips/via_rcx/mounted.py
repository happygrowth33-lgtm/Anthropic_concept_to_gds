"""Verify all simulated filesystem inputs from inside the sandbox before launching OpenROAD."""
from pathlib import Path
import hashlib,os,sys,json
if not __debug__:raise RuntimeError('assertions required')
corner=os.environ['CORNER']
assert corner in ('SS','FF','TT') and os.environ['BLOCK']=='npu_flash_end'
assert os.environ['CLK_PS']==os.environ['CHECK_PS']=='1000'
table=json.loads(Path('/tmp/inputs.json').read_text())
for name,expected in table.items():
    with open(name,'rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    if digest!=expected:raise RuntimeError(name)
    print('VERIFIED_FILE',name,digest,flush=True)
print('SIGNOFF_START',corner,len(table),flush=True)
if len(sys.argv)>1 and sys.argv[1]=='check':sys.exit(0)
tool='/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad'
os.execv(tool,[tool,'-exit','-no_init','-no_splash','-threads','1','/proj/flow/signoff.tcl'])
