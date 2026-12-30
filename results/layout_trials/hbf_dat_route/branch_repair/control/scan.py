"""Read-only path distribution probe at the current common I/O constraint."""
from pathlib import Path
import sys,json
from unittest.mock import patch
diag,root,home,work,folder=map(Path,sys.argv[1:-1])
c=sys.argv[-1]
sys.path.insert(0,str(diag))
import probe
ref=work/'driver/check'/c
expected=json.loads((ref/(c+'.json')).read_text())
original=probe.tcl('hbf_dat')
assert (ref/'check.tcl').read_text().startswith(original)
prefix=original.split('# slack by kind of path:')[0]
budget=original[original.index('# Pins that go with a clock'):original.index('set rule ""')]
program=prefix+'\n'+budget+'\n'+(folder/'scan.tcl').read_text()
assert program.count('0.2 * $check_ps')==1 and program.count('estimate_parasitics -global_routing')==1
target=folder/c
with patch.object(probe,'tcl',return_value=program):
    probe.run(root,home,expected['run'],c,target,guided=work/'driver/apply/drive.odb')
new=json.loads((target/(c+'.json')).read_text())
for base,m in [(ref,expected),(target,new)]:
    assert m['inputs'].pop('check.tcl')==probe.sha(base/'check.tcl')
assert new==expected
print('CONTROL_INPUT_OK',c)
