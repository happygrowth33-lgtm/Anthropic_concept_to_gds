"""Regression checks for selection, using the measured 73-net candidate in memory."""
from copy import deepcopy
from pathlib import Path
import json
import sys
import tempfile
from qualify import select

def check(new,previous):
    case=json.loads((new/'timing.json').read_text())
    with tempfile.TemporaryDirectory() as loc:
        path=Path(loc)
        (path/'resources.json').write_bytes((new/'resources.json').read_bytes())
        def reject(data):
            (path/'timing.json').write_text(json.dumps(data))
            try:select(path,previous)
            except AssertionError:return
            raise AssertionError('accepted an invalid comparison')
        reject({k:v for k,v in case.items() if k!='FF'})
        if len(case)!=3:
            print('Incomplete measurement rejected')
            return
        select(new,previous)
        for c,field,bad in [('SS','slew_violations',1),('FF','hold_ps',-1),('TT','common_setup_ps',-2),
                            ('SS','common_setup_tns',-100000),('TT','fanout_violations',1),
                            ('FF','cap_violations',1),('SS','clock_slew_at_macros_ps',101)]:
            copy=deepcopy(case)
            copy[c]['modified'][field]=bad
            reject(copy)
        copy=deepcopy(case)
        copy['TT']['input_hashes_equal_except_guide_db']=False
        reject(copy)
        print('Valid candidate accepted for detailed routing, nine negative controls rejected')


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    check(*map(Path,sys.argv[1:]))
