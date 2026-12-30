"""Compare every named OpenRCX net. The R sum covers segments, including branches."""
from collections import Counter
from pathlib import Path
import csv, hashlib, json, sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from compare import mapping, resistance_sum, spef, sha
if not __debug__: raise RuntimeError()
def main(a,b,d):
    inputs=[p/'6_final.spef' for p in (a,b)]
    for p in inputs:
        with p.open('rb') as f:
            h=f.read(8192)
            assert b'*C_UNIT 1 PF' in h and b'*R_UNIT 1 OHM' in h
    assert mapping(inputs[0])==mapping(inputs[1])
    assert sha(a/'6_final.v')==sha(b/'6_final.v')
    rows=[]
    seen=set()
    target='r_pl_data[90]'
    for u,v in zip(*(spef(p,hashlib.sha256()) for p in inputs),strict=True):
        name,old,raw=u
        n,new,change=v
        assert n==name and n not in seen
        seen.add(n)
        if name!=target and raw==change:
            continue
        terms=[q[q.index(b'*CONN\n')+1:q.index(b'*CAP\n')] for q in (raw,change)]
        assert Counter(terms[0])==Counter(terms[1])
        r0,r1=map(resistance_sum,(raw,change))
        rows.append((name,old,new,new-old,r0,r1,r1-r0,int(raw!=change)))
    assert target in seen and len(seen)==29402
    with (d/'rc.csv').open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow(['net','R3_fF','R4_fF','delta_fF','R3_sum_R_ohm','R4_sum_R_ohm','delta_sum_R_ohm','record_changed'])
        w.writerows(rows)
    row,=[row for row in rows if row[0]==target]
    metrics=dict(nets=len(seen),records_changed=sum(x[-1] for x in rows),cap_changed=sum(x[3]!=0 for x in rows),
                 R_sum_changed=sum(x[6]!=0 for x in rows),target=target,target_delta_fF=str(row[3]),
                 target_delta_sum_R_ohm=str(row[6]),max_abs_delta_fF=str(max(abs(x[3]) for x in rows)),
                 cap_total_delta_fF=str(sum(x[3] for x in rows)),spef=[sha(p) for p in inputs],
                 identical_name_map=True,identical_terminal_sets=True,approved=False)
    (d/'rc.json').write_text(json.dumps(metrics,indent=2)+'\n')
    print('RC_DELTA',metrics)
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
