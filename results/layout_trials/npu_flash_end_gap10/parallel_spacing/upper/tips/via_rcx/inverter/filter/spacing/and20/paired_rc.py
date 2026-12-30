"""Compare the extracted candidate with exactly the I126 base, by SPEF net and unit."""
from pathlib import Path
import json,sys,csv,hashlib,collections
from decimal import Decimal
from itertools import zip_longest
sys.path.insert(0,str(Path(__file__).resolve().parents[7]/'extracted'))
from spef import spef
if not __debug__:raise RuntimeError()
def digest(k):
    with k.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main(e4,trial,edit,dest):
    data=json.loads(edit.read_text())
    assert data['before']==digest(e4/'6_final.def') and data['after']==digest(trial/'6_final.def')
    selected=data['changed']
    assert len(selected)==20
    assert data['nets']==29430
    assert sum(not v['m2_length_nm'][0] for v in selected.values())==8
    assert all(abs(v['m2_length_nm'][1]-v['m2_length_nm'][0])==9 for v in selected.values())
    db=[x/'6_final.spef' for x in (e4,trial)]
    sums=[hashlib.sha256(),hashlib.sha256()]
    seen=set();rows=[]
    count=collections.Counter()
    change=collections.Counter()
    for a,b in zip(*(spef(p,h) for p,h in zip(db,sums)),strict=True):
        n,base,u=a;m,now,v=b
        assert n==m and n not in seen
        seen.add(n)
        kind='adjacent'
        if n in selected:kind='stack' if not selected[n]['m2_length_nm'][0] else 'moved'
        count[kind]+=1
        if u!=v:count[kind+'_record']+=1
        if now!=base:count[kind+'_cap']+=1
        change[kind]+=now-base
        if u!=v or n in selected:
            old,new=selected[n]['m2_length_nm'] if n in selected else ('','')
            rows.append([n,kind,old,new,base,now,now-base,int(u!=v)])
    assert len(seen)==29402 and seen>=selected.keys()
    assert count['moved']==12 and count['stack']==8
    summary=dict(input_sha=[digest(p) for p in db],no_date_sha=[h.hexdigest() for h in sums],
                 count=dict(count),total=29402,changes_fF={k:str(v) for k,v in change.items()})
    with (dest/'paired.csv').open('w') as f:
        w=csv.writer(f);w.writerow('net type m2_before_nm m2_after_nm before_fF after_fF delta_fF different'.split())
        w.writerows(rows)
    (dest/'rc.json').write_text(json.dumps(summary,indent=1)+'\n')
    print(summary['count'],summary['changes_fF'])
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
