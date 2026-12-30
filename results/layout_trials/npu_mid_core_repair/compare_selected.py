"""Check the five-iteration routes before and after the selected gather changes."""
from pathlib import Path
import csv
import json
import sys
from compare_fixed import inspect,sha

root=Path(__file__).resolve().parent
chosen=root/'gather/selected'
def collect(first,trial):
    old=json.loads((root/'bypass_screen/fixed_comparison.json').read_text())['fixed']
    terms={}
    for name in ('macros.tsv','terminals.tsv','source.sha256'):
        terms[name]=sha(first/name)
        assert terms[name]==sha(trial/name)
    assert len((trial/'terminals.tsv').read_text().splitlines())==10898
    assert (trial/'ok').exists()
    assert sha(trial.parent/'selected.odb')==(chosen/'selected.sha256').read_text().split()[0]
    assert sha(trial.parent/'pins-0.txt')==sha(trial.parent/'pins-1.txt')==sha(chosen/'pins-1.txt')
    assert 'SAVED_SELECT_CHECK reopen=1 moved=27 sized=5 fixed=2048 guides=0' in (chosen/'recheck.log').read_text()
    for case in [first,trial]:
        text=(case/'route.log').read_text()
        assert 'fixed=2048 other=73836' in text and 'MID_MEASURED' in text and 'stopping only this trial' not in text
    first_set,a=inspect(first)
    trial_set,b=inspect(trial)
    assert a['guide_sha256']==old['guide_sha256'] and a['layer_overflow']==old['layer_overflow']
    assert a['layer_overflow']['Total']==36286 and a['capacity']==b['capacity']
    assert b['routed_nets']==73836 and first_set==trial_set
    delta=[]
    for key,x in a['layer_overflow'].items():
        y=b['layer_overflow'][key]
        delta.append(dict(layer=key,capacity=a['capacity'][key],before=x,after=y,delta=y-x))
    r=dict(scope='Five FastRoute iterations with the same 2048 pre-routed feedthroughs, 73836 other nets, ports and macro coordinates. '
                  'Only 27 cell locations and five drive strengths changed. Congestion allowed for diagnosis only.',
           inputs=terms,selected_odb_sha256=sha(trial.parent/'selected.odb'),before=a,after=b,layer_delta=delta)
    (chosen/'route.json').write_text(json.dumps(r,indent=2)+'\n')
    with (chosen/'overflow.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(delta[0]),lineterminator='\n')
        w.writeheader();w.writerows(delta)
    (chosen/'route.log').write_bytes((trial/'route.log').read_bytes())
    print('MID_COMPARISON',delta[-1])

if __name__=='__main__':collect(*map(Path,sys.argv[1:]))
