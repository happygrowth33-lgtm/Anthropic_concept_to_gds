"""Unaltered project GRT timing probe, followed by a read-only SRAM path report."""
from pathlib import Path
import sys
from unittest.mock import patch
import json

top=Path(__file__).resolve().parent
sys.path.insert(0,str(top.parents[1]/'global_corner'))
import probe


def measure(root,home,guided,corner,target,ref):
    prior=ref/'check'/corner
    expected=json.loads((prior/(corner+'.json')).read_text())
    base=probe.tcl('hbf_dat')
    assert base==(prior/'check.tcl').read_text() and base.rstrip().endswith('puts "GRT_DONE $block $corner $latency"')
    code=base+'\n'+(top/'bus.tcl').read_text()
    with patch.object(probe,'tcl',return_value=code):
        probe.run(root,home,expected['run'],corner,target,guided=guided)
    now=json.loads((target/(corner+'.json')).read_text())
    assert now['inputs'].pop('check.tcl')==probe.sha(target/'check.tcl')
    assert expected['inputs'].pop('check.tcl')==probe.sha(prior/'check.tcl')
    assert now['inputs'].pop('guided_odb')==probe.sha(guided)
    assert expected['inputs'].pop('guided_odb')==json.loads((ref/'resources.json').read_text())['trial_odb_sha256']
    assert now==expected
    print('BUS_INPUT_OK',corner)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    root,home,db,corner,dest,ref=sys.argv[1:]
    measure(Path(root),Path(home),Path(db),corner,Path(dest),Path(ref))
