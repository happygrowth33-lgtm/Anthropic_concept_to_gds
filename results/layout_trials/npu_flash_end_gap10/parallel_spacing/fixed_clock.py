"""Use DEF USE CLOCK declarations in addition to the conservative name exclusions."""
import json,sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch
import plan
from trial import TRIMS

def uses(path):
    use={}
    inside=False
    with path.open() as f:
        for line in f:
            if line.startswith('NETS '):inside=True
            if not inside:continue
            if line.startswith('END NETS'):break
            if line.startswith('    - '):net=line.split()[1].replace('\\','')
            if '+ USE ' in line:
                assert net not in use
                use[net]=line.split('+ USE ')[-1].split()[0]
    assert sum(k=='CLOCK' for k in use.values())==431
    return use

def changed(edits):
    return {e['net'] for e in edits}|{n for n,_,_ in TRIMS}
def run(parent,band,out):
    use=uses(parent)
    original=plan.Span.editable
    def allowed(z):return original(z) and use[z.net]=='SIGNAL'
    with patch.object(plan.Span,'editable',allowed):
        edits=plan.solve(band,77640)
    assert all(use[n]=='SIGNAL' for n in changed(edits))
    print('FROZEN_CLOCK',len(edits),len(changed(edits)),sum(m['extension'] for m in edits))
    with out.open('x') as f:json.dump(edits,f,indent=1)
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
