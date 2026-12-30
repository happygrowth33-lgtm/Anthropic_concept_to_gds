"""Keep the control edits and restore the data buffer driving the worst SS path."""
import json
import sys
from pathlib import Path
from changes import build, groups

def choose(src, dest, parent):
    old=json.loads((parent/'selected.json').read_text())
    assert set(old)=={'_065708_','_065720_','place20576','place22114'}
    data=(parent/'comparison/SS-after/probe.log').read_text()
    assert 'EST-0026' not in data and 'BRANCH_CONTROL_VERIFIED after SS' in data
    def first(key):
        line=next(s for s in data.splitlines() if s.startswith('CONTROL_PATH SS '+key+' max '))
        return line.split()[4:]
    assert first('place22114')==first('block')
    assert first('block')[1].startswith('u_wr.u_ld.u_enc1.d1[58]')
    assert first('block')[2].startswith('u_wr.u_ld.u_enc1.o_code[534]')
    original=dict(groups)
    try:
        groups['op']={k:v for k,v in groups['op'].items() if k in old}
        groups['valid']={k:v for k,v in groups['valid'].items() if k in old}
        build(src,dest,'op-valid')
    finally:
        groups.update(original)
    old.pop('place22114')
    assert old==json.loads((dest/'selected.json').read_text())

if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    choose(*map(Path,sys.argv[1:]))
