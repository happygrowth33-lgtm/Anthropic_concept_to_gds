"""Additional read-only branch diagnostics using the same GRT timing inputs."""
from pathlib import Path
import sys
from unittest.mock import patch
import json

top=Path(__file__).resolve().parent
sys.path.insert(0,str(top.parents[1]/'global_corner'))
import probe


def measure(root,home,guided,corner,target,reference):
    ref=reference/'check'/corner
    expected=json.loads((ref/(corner+'.json')).read_text())
    assert probe.sha(guided)==expected['inputs']['guided_odb']
    base=probe.tcl('hbf_dat')
    assert base==(ref/'check.tcl').read_text()
    marker='\n# slack by kind of path:'
    assert base.count(marker)==1
    tcl=base.split(marker)[0]+'\n'+(top/'address.tcl').read_text()
    with patch.object(probe,'tcl',return_value=tcl):
        probe.run(root,home,expected['run'],corner,target,guided=guided)
    new=json.loads((target/(corner+'.json')).read_text())
    assert new['inputs'].pop('check.tcl')==probe.sha(target/'check.tcl')
    assert expected['inputs'].pop('check.tcl')==probe.sha(ref/'check.tcl')
    assert new==expected
    print('ADDRESS_INPUT_OK',corner)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    root,home,db,corner,dest,base=sys.argv[1:]
    measure(Path(root),Path(home),Path(db),corner,Path(dest),Path(base))
