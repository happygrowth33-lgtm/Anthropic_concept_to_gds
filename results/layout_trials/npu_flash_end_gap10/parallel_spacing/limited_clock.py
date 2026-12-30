"""Study the three remaining pairs after protecting all 431 clock nets."""
import json,sys
from pathlib import Path
from fixed_clock import changed,uses
def join(parent,folder,target):
    a,b=(json.loads((folder/n).read_text()) for n in ('frozen.json','v3.json'))
    modes=uses(parent)
    assert all(modes[k]=='SIGNAL' for k in changed(a))
    pairs=json.loads((folder/'trial5.json').read_text())['markers']
    assert len(pairs)==6
    keep={'_07859__s2','u_rd.lane[3].u_c/_40_','splitnet__14342__s2_1697'}
    selected=[v for v in b if v['net'] in keep]
    assert len(selected)==3 and {v['net'] for v in selected}==keep
    assert all(modes[n]=='CLOCK' for n in keep)
    result=a+selected
    with target.open('x') as f:json.dump(result,f,indent=1)
    print('LIMITED_CLOCK',len(changed(result)),len(result),sum(m['extension'] for m in result),sum(m['extension'] for m in selected))
if __name__=='__main__':join(*map(Path,sys.argv[1:]))
