"""Check the north M5/M6 bridge edit against all project window rules."""
from pathlib import Path
from collections import Counter
import sys, hashlib, json, struct
import drc_asap7 as deck
import mdrc

if not __debug__:
    raise RuntimeError('checks required')
def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

from bridge import shift

def run(base, out, tag):
    src=base/(tag+'.gds')
    proof=base/tag
    original=json.loads((proof/'checks.json').read_text())
    assert original['input_sha256']==sha(src)
    assert original['tag']==tag and len(original['rules'])==265 and not original['latchup']
    for p in map(Path,[deck.__file__,mdrc.__file__,mdrc.DECK,Path(mdrc.__file__).with_name('drc_own.py'),mdrc.E._name]):
        assert sha(p)==original['code'][p.name]
    data=src.read_bytes()
    changed,offset=shift(data)
    assert shift(changed,True)==(data,offset)
    path=out/(tag+'-bridge.gds')
    path.write_bytes(changed)
    del data,changed
    deck.start(str(path))
    assert deck.DBU==.00025 and deck.MARGIN==2 and not deck.PLACES
    row='north-04.json'
    assert sha(proof/row)==dict(original['order'])[row]
    before=json.loads((proof/row).read_text())
    box=tuple(before['bbox'])
    hits,names,area,upper=deck.window(box)
    assert sorted(k for k in names if not k.startswith('ACTIVE.LUP'))==original['rules'] and not upper
    delta=[a-b for a,b in zip(before['areas'],area)]
    def multiset(lst):
        return Counter((rule,owner,tuple(b),str(t)) for rule,owner,b,t in lst)
    a=multiset(before['markers'])
    b=multiset(hits)
    added,removed=b-a,a-b
    text=dict(tag=tag,source=sha(src),candidate=sha(path),window=box,index=4,dbu_nm=.25,rule_count=265,
        before=len(before['markers']),after=len(hits),added=list(added.elements()),removed=list(removed.elements()),
        area_reduction_dbu2=delta,changed_y_offsets=offset,approved=False,full_drc=False)
    (out/(tag+'.json')).write_text(json.dumps(text,indent=2)+'\n')
    (out/(tag+'-after.json')).write_text(json.dumps(dict(label='north',index=4,bbox=box,markers=hits,areas=area),separators=(',',':'))+'\n')
    print('DELTA',tag,delta,added.total(),removed.total(),list(removed.items())[:2],flush=True)
    dy=original['offset_dbu']
    assert not added and removed.total()==2
    assert delta==[0,0,0,0,0,0,0,0,0]
    assert {r for r,*_ in removed}=={'OWN.M5.S.3','OWN.M5.S.4'}
    assert all(bb==(510720,5378260+dy,510816,5378260+dy) for _,_,bb,_ in removed)
    print('BRIDGE_CHECKED',tag,flush=True)
if __name__=='__main__':
    run(Path('/tmp/source'),Path('/work'),sys.argv[1])
