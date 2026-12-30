"""Repeat the 93-buffer trial setup, adding only read-only path queries."""
import sys,json,hashlib
from pathlib import Path
from unittest.mock import patch
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[1]))
import measure
from measure import probe
if not __debug__:raise RuntimeError('Enable assertions')

def run(rt,home,ref,odb,dest,corner,mode):
    assert corner in ['SS','TT','FF'] and mode in ['cross','reference']
    hist=ref/'check'/corner
    model=json.loads((hist/(corner+'.json')).read_text())
    saved=json.loads((here.parent/'measured/checked.json').read_text())
    parent=json.loads((ref/'resources.json').read_text())
    digest=(saved if mode=='cross' else parent)['trial_odb_sha256']
    assert digest==probe.sha(odb)
    original=(hist/'check.tcl').read_text()
    assert original==probe.tcl('hbf_dat')+'\n'+(here.parents[1]/'bus.tcl').read_text()+(here.parents[1]/'enable/enable.tcl').read_text()
    if mode=="reference":
        # Preserve the original clocking and pin budgets. Reference metrics
        # must reproduce the stored common TNS, WNS and clock latency.
        head=original.split('# slack by kind of path:')[0]
        budget=original[original.index('# Pins that go with a clock'):original.index('set rule ""')]
        checks=original[original.index('puts "GRT_RULE"'):original.index('foreach {name from to} {reg clk clk in io clk out clk io thru io io} {',original.index('puts "GRT_RULE"'))]
        original=head+'\n'+budget+'\n'+checks
        assert original.count('0.2 * $check_ps')==original.count('estimate_parasitics -global_routing')==1
    program=original+'\n'+(here/'paths.tcl').read_text()
    with patch.object(probe,'tcl',return_value=program):
        probe.run(rt,home,model['run'],corner,dest,guided=odb)
    now=json.loads((dest/(corner+'.json')).read_text())
    assert now['inputs'].pop('guided_odb')==digest
    assert model['inputs'].pop('guided_odb')==parent['trial_odb_sha256']
    assert now['inputs'].pop('check.tcl')==probe.sha(dest/'check.tcl')
    assert model['inputs'].pop('check.tcl')==probe.sha(hist/'check.tcl')
    assert now==model
    print('CROSS_INPUT_OK',corner,mode,flush=True)
if __name__=='__main__':run(*map(Path,sys.argv[1:6]),*sys.argv[6:])
