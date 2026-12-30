"""Measure a three-cell revision on exactly the same Tcl queries as the four-cell revision."""
from pathlib import Path
import json,sys
from unittest.mock import patch
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[1]))
from measure import probe
if not __debug__:raise RuntimeError()
def run(root,home,old,new,out,role,corner):
    assert role in ('before','after') and corner in ('SS','TT','FF')
    base=old/corner
    record=json.loads((base/(corner+'.json')).read_text())
    iph=record['inputs']
    plan=json.loads((new/'checked.json').read_text())
    assert plan['parent_odb_sha256']==probe.sha(old/'drive.odb')==iph['guided_odb']
    assert plan['trial_odb_sha256']==probe.sha(new/'drive.odb')
    assert plan['guides_sha256']==probe.sha(old/'drive.guide')==probe.sha(new/'drive.guide')
    script=base/'check.tcl'
    assert iph['check.tcl']==probe.sha(script)
    baseline=script.read_text()
    assert baseline.startswith(probe.tcl('hbf_dat')) and baseline.count('estimate_parasitics -global_routing')==1
    # Keep the restored buffer in the query so all three variants use the same Tcl.
    assert set(plan['edits'])=={'_065708_', '_065720_', 'place20576'}
    program=(new.parent/'core4/comparison/SS-after/check.tcl').read_text()
    assert program.startswith(baseline+'\n')
    assert 'foreach cell {_065708_ _065720_ place20576 place22114}' in program
    assert program.count('estimate_parasitics -global_routing')==1
    db=(old if role=='before' else new)/'drive.odb'
    with patch.object(probe,'tcl',return_value=program):
        probe.run(root,home,record['run'],corner,out,guided=db)
    got=json.loads((out/(corner+'.json')).read_text())
    iph['guided_odb']=probe.sha(db)
    iph['check.tcl']=probe.sha(out/'check.tcl')
    assert record==got and (out/'check.tcl').read_text()==program
    print('BRANCH_CONTROL_VERIFIED',role,corner,iph['guided_odb'])
if __name__=='__main__':run(*map(Path,sys.argv[1:6]),*sys.argv[6:])
