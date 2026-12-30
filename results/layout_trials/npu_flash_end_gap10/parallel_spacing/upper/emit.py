"""Append the signal-only upper patch set to the complete C3 DEF and GDS."""
from solve import *
import def_patch
from overlay_top import patch as write_gds
import hashlib

def export(c3,edits,dest):
    items=json.loads(edits.read_text())
    masks=uses(c3/'6_final.def')
    assert len(items)==3644 and len({v['net'] for v in items})==2445
    assert all(clear(v['box']) and masks[v['net']]=='SIGNAL' for v in items)
    with patch.object(def_patch,'TRIMS',[]):
        def_patch.main(c3/'6_final.def',edits,dest)
    write_gds(c3/'6_final.gds',edits,dest/'6_final.gds')
if __name__=='__main__':export(*map(Path,sys.argv[1:]))
