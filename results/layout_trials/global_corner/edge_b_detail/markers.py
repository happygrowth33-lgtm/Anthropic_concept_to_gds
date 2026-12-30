"""Freeze rechecked pass counts separately from the two available marker snapshots."""
import csv
from collections import Counter
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/'hbf_dat_route'))
from route_markers import parse,signals


def summarize(folder,out):
    text=(folder/'detail.log').read_text()
    parts=re.split(r'\[INFO DRT-0195\] Start (\d+)\w\w [^\n]*iteration\.',text)[1:]
    checks=[]
    for n,log in zip(parts[::2],parts[1::2]):
        n=int(n)
        total=re.search(r'DRT-0199\]\s+Number of violations = (\d+)\.',log)
        if not total:continue
        table=log.split('Viol/Layer')[-1].split('[INFO')[0].strip().splitlines()
        layers=table[0].split()
        rules={}
        by_layer=Counter()
        for line in table[1:]:
            row=line.split()
            amounts=list(map(int,row[-len(layers):]))
            label=' '.join(row[:-len(layers)])
            rules[label]=sum(amounts)
            by_layer.update(dict(zip(layers,amounts)))
        assert sum(rules.values())==int(total[1])==by_layer.total()
        assert n==len(checks)
        checks.append(dict(pass_number=n+1,confirmed=int(total[1]),rules=rules,layers=dict(by_layer)))
    assert checks[0]['confirmed']==16406 and checks[13]['confirmed']==95
    with (HERE.parent/'measured/npu_edge_b/capacity/trial.tsv').open() as fp:
        changed={r['net'] for r in csv.DictReader(fp,delimiter='\t')}
    assert len(changed)==31
    reports=[]
    prev=Counter()
    items=[]
    for n in (5,10):
        name=f'5_route_drc.rpt-{n}.rpt'
        raw=(folder/'work/reports/asap7/npu_edge_b/base'/name).read_bytes()
        bag=parse(raw.decode())
        assert bag.total()==checks[n]['confirmed']
        assert Counter(r[1] for r in bag.elements())==Counter(checks[n]['layers'])
        same=prev&bag
        shared=same.copy()
        supply=incident=0
        for k in sorted(bag.elements()):
            sources=set(signals(k))
            on_power=bool(sources&{'VSS','VDD'})
            revised=bool(changed&sources)
            reuse=shared[k]>0
            shared[k]-=int(reuse)
            supply+=on_power
            incident+=revised
            items.append([n+1,k[0],k[1],*k[2],' '.join(k[3]),int(reuse),int(on_power),int(revised)])
        reports.append(dict(pass_number=n+1,markers=bag.total(),by_rule=dict(Counter(x[0] for x in bag.elements())),
                         same_as_previous=same.total(),unchanged_rules=dict(Counter(x[0] for x in same.elements())),
                         named_supply=supply,mentions_edited_net=incident,sha256=hashlib.sha256(raw).hexdigest()))
        (out/(name+'.gz')).write_bytes(gzip.compress(raw,mtime=0))
        prev=bag
    (out/'detail.log.gz').write_bytes(gzip.compress(text.encode(),mtime=0))
    with (out/'markers.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['pass','rule','layer','x1_nm','y1_nm','x2_nm','y2_nm','sources','exact_previous_match','supply_named','edited_guide_net_named'])
        w.writerows(items)
    with (out/'NPU-edge-B-KO.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['완료 회차','재검사 위반','단락 계열','금속 간격','기타 규칙','위치 대조 자료'])
        for row in checks:
            shorts=row['rules'].get('Short',0)
            space=row['rules'].get('Metal Spacing',0)
            w.writerow([row['pass_number'],row['confirmed'],shorts,space,row['confirmed']-shorts-space,'포함' if row['pass_number'] in (6,11) else '미포함'])
    data=dict(passes=checks,reports=reports,scope='Only confirmed totals, with saved geometry at passes 6 and 11.')
    (out/'summary.json').write_text(json.dumps(data,indent=2)+'\n')
    print(len(checks),checks[-1],reports[-1])


if __name__=='__main__':
    if not __debug__:raise ValueError('enable assertions')
    summarize(Path(sys.argv[1]),HERE/'measured')
