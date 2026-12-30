"""I126, then VDD-only, then complete R3. Identify changed signal parasitics at each step."""
from pathlib import Path
import csv,sys,hashlib,json
from collections import Counter
from decimal import Decimal
from compare import spef,mapping,resistance_sum,sha
if not __debug__:raise RuntimeError()
def main(initial,control,r3,signals,out):
    defs=[initial/'6_final.def',control/'control.def',r3/'6_final.def']
    paths=[initial/'6_final.spef',control/'control.spef',r3/'6_final.spef']
    selected=json.loads(signals.read_text())['changed']
    full=json.loads((out/'rc.json').read_text())
    assert [sha(p) for p in defs]==['c7a8f95ea45ddf9c464512c1fbdd209557629cebcdb4ff8dcf131967d7b2cd35','2536256041767bee8eca9eb293fbb5626b82f205e780bcb47a9be7b433a979c7','0f4948a29a305471ead13ceb280afbecb3341ce4d70a2745087545fe6a18c30c']
    assert sha(initial/'6_final.v')==sha(control/'control.v')==sha(r3/'6_final.v')
    assert len({mapping(p) for p in paths})==1
    totals=Counter()
    changed=[set(),set(),set()]
    rows=[];seen=set();rss=[set(),set(),set()]
    for a,b,c in zip(*(spef(p,hashlib.sha256()) for p in paths),strict=True):
        n=a[0]
        assert n==b[0]==c[0] and n not in seen
        seen.add(n)
        if a[2]==b[2]==c[2]:continue
        old,grid,final=a[1],b[1],c[1]
        pins=[Counter(d[d.index(b'*CONN\n')+1:d.index(b'*CAP\n')]) for d in (a[2],b[2],c[2])]
        assert pins[0]==pins[1]==pins[2]
        deltas=[grid-old,final-grid,final-old]
        ra,rb,rc=[resistance_sum(p[2]) for p in (a,b,c)]
        for i,(x,y) in enumerate(zip(deltas,[rb-ra,rc-rb,rc-ra])):
            if x:changed[i].add(n)
            if y:rss[i].add(n)
            totals[i]+=x
        if any(deltas) or ra!=rc:
            rows.append([n,int(n in selected),old,grid,final,*deltas,rb-ra,rc-rb])
    assert len(seen)==29402 and len(selected)==76
    p,v,r=changed
    assert len(r)==full['per_group']['all']['cap_changed'] and totals[0]+totals[1]==totals[2]==Decimal(full['per_group']['all']['delta_cap_fF'])
    assert not rss[0] and rss[1]==rss[2]==set(selected)
    data=dict(spec='I126 -> I126 with updated VDD only -> full R3',nets=len(seen),steps=['VDD','signals_after_VDD','overall'],
        design=[sha(x) for x in defs],spef=[sha(x) for x in paths],cap_changed=[len(t) for t in changed],
        segment_sum_changed=[len(t) for t in rss],delta_fF=[str(totals[i]) for i in range(3)],
        cap_exclusive_vdd=len(p-v),cap_exclusive_signals=len(v-p),cap_both=len(v&p),cancelled=len((v|p)-r),
        directly_changed_signals_in_step=[len(t&set(selected)) for t in changed],pin_matches=True,approved=False)
    with (out/'attribution.csv').open('w',newline='') as f:
        c=csv.writer(f);c.writerow('net signal_edited I126_fF VDD_only_fF R3_fF delta_VDD_fF delta_signal_fF delta_all_fF VDD_delta_segment_sum_ohm signal_delta_segment_sum_ohm'.split())
        c.writerows(rows)
    (out/'attribution.json').write_text(json.dumps(data,indent=1)+'\n')
    print('paired', {k:v for k,v in data.items() if k not in ['design','spef']})
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
