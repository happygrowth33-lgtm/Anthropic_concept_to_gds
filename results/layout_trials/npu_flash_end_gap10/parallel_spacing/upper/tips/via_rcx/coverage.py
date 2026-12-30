"""Join full-deck wire markers to the independent original M4/M5 overlays by DBU.
Do not treat spatial correspondence as a verification of a revised GDS.
"""
from pathlib import Path
from collections import Counter
import gzip,json,sys,hashlib,csv

if not __debug__:
    raise RuntimeError('Enable assertions')


def load(p):
    with (gzip.open(p,'rt') if p.suffix=='.gz' else p.open()) as f:
        return json.load(f)


def run(first,second,base,where,n):
    src=Path(__file__).resolve().parents[1]
    lower=src.parents[1]/'measured'
    manifest=load(second/'inputs.json')
    assert manifest['gds']==(base/'drawn.ok').read_text().split()[0]
    parent=load(base/'connect.json')
    assert load(lower/'limited/parent_connect.json')['layout']==parent['layout']=='bd84fc7ab05eb7d9'
    lo=load(lower/'local_before.json')
    hi=load(src.parent/'measured/upper.json.gz')
    assert lo['rules']==hi['rules'] and len(lo['rules'])==20
    assert load(lower/'limited/local_final.json')['markers']==[]
    candidate=load(src/'measured/summary.json')
    assert candidate['parent_markers'][-1]==0 and candidate['layout']=='a513e062a30b3038'
    overlays=Counter(tuple(x) for x in (lo['markers']+hi['markers']))
    assert sum(overlays.values())==len(overlays)
    wire=Counter()
    totals=Counter()
    dig=hashlib.sha256()
    parts=[]
    seen=set()
    for i in range(n+1):
        [p]=[q for q in [d/('%06d.gz'%i) for d in (first,second)] if q.is_file()]
        row=load(p)
        packed=json.dumps(row['result'],sort_keys=True,separators=(',',':')).encode()
        assert hashlib.sha256(packed).hexdigest()==row['sha'] and row['key'] not in seen
        seen.add(row['key'])
        dig.update((row['key']+' '+row['sha']+'\n').encode())
        if i==0:
            latchup=row['result'][0]
            continue
        for rule,origin,bounds,desc in row['result'][0]:
            totals[origin]+=1
            if origin=='wires':
                key=(rule,*bounds)
                wire[key]+=1
                y=bounds[1]/4
                zone='lower' if y<=lo['max_y_nm'] else ('upper' if y>=hi['min_y_nm'] else 'middle')
                parts.append([i,zone,int(key in overlays),*key])
    common=wire&overlays
    misses=wire-overlays
    summary=dict(original_layout=parent['layout'],gds=manifest['gds'],cache_sha256=dig.hexdigest(),
                 checked=n,total_regions=990,latchup=latchup,totals=totals,wire_rules=Counter(p[3] for p in parts),
                 area=Counter(p[1] for p in parts),projection=len(overlays),matched=sum(common.values()),
                 unmatched=sum(misses.values()),first_unmatched=[list(k) for k in list(misses)[:12]],
                 approved=False,full_candidate_verified=False)
    print(n,totals,summary['area'],'common',summary['matched'],'other',summary['unmatched'])
    print('unmatched',summary['first_unmatched'][:2])
    where.mkdir(parents=True,exist_ok=True)
    (where/'coverage.json').write_text(json.dumps(summary,indent=2)+'\n')
    with (where/'coverage.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('region zone matched rule xmin_dbu ymin_dbu xmax_dbu ymax_dbu'.split())
        w.writerows(parts)


if __name__ == '__main__':
    run(*map(Path,sys.argv[1:5]),int(sys.argv[5]))
