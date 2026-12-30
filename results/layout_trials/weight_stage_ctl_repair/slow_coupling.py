"""Separate the extracted capacitance of each newly affected SS net by partner."""
import csv
from collections import defaultdict
import json
from pathlib import Path
import sys

out = Path(__file__).resolve().parent/'measured'
changes = json.loads((out/'ss_new_nets.json').read_text())['nets']
with (out/'rc.csv').open() as stream:
    edited = {name for row in csv.DictReader(stream) for name in (row['net'],row['output'])}
edited.add('net326')


def extract(path):
    answer = {}
    with path.open('rb') as f:
        ids = {}
        unit = False
        for line in f:
            if line.strip() == b'*C_UNIT 1 PF':
                unit=True
            if line.strip() == b'*NAME_MAP':
                break
        assert unit
        for line in f:
            if line.startswith(b'*PORTS'):
                break
            if line.startswith(b'*'):
                k, n = line.split(None,1)
                ids[k] = n.strip().decode()
        for line in f:
            if not line.startswith(b'*D_NET '):
                continue
            _, key, total = line.split()
            name = ids[key]
            if name not in changes:
                continue
            pairs = defaultdict(float)
            ground=0
            pins=set()
            section=None
            for line in f:
                line=line.strip()
                if line == b'*END':
                    break
                if line in (b'*CAP', b'*CONN', b'*RES'):
                    section=line
                    continue
                if section==b'*CONN' and line.startswith(b'*I '):
                    pins.add(line.split()[1])
                if section!=b'*CAP' or not line:
                    continue
                fields=line.split()
                ff=1000*float(fields[-1])
                if len(fields)==3:
                    ground+=ff
                    continue
                assert len(fields)==4
                neighbors=[p for p in fields[1:3] if p.split(b':')[0]!=key and p not in pins]
                assert len(neighbors)==1, (line,neighbors)
                neighbor=neighbors[0].split(b':')[0]
                other=ids.get(neighbor,neighbor.decode())
                pairs[other]+=ff
            value=float(total)*1000
            coupled=sum(pairs.values())
            assert abs(value-(ground+coupled))<0.001,(name,value,ground,coupled)
            answer[name]=dict(total=value,ground=ground,coupled=coupled,pairs=dict(pairs))
            if set(answer)==set(changes):
                break
    assert set(answer)==set(changes)
    return answer


old, new = [extract(Path(p)) for p in sys.argv[1:3]]
report={}
records=[]
for name, before in old.items():
    after=new[name]
    assert abs(before['total']-changes[name]['wire_fF_before'])<1.e-6
    assert abs(after['total']-changes[name]['wire_fF_after'])<1.e-6
    delta = {key:round(after[key]-before[key],6) for key in ['total','ground','coupled']}
    parts=[]
    for other in sorted(set(before['pairs'])|set(after['pairs'])):
        orig=before['pairs'].get(other,0)
        now=after['pairs'].get(other,0)
        parts.append((other,now-orig))
        records.append((name,other,round(orig,7),round(now,7),round(now-orig,7),int(other in edited)))
    touched={n:round(v,7) for n,v in parts if n in edited and abs(v)>1.e-7}
    other_delta = sum(v for n,v in parts if n not in edited)
    report[name]=dict(delta_fF=delta,changed_nets_fF=touched,all_other_partners_delta_fF=round(other_delta,7),
                      partners_before=len(before['pairs']), partners_after=len(after['pairs']))
    print(name,report[name])
(out/'ss_coupling.json').write_text(json.dumps(report,indent=2)+'\n')
with (out/'ss_coupling.csv').open('w',newline='') as f:
    w=csv.writer(f,lineterminator='\n')
    w.writerow(['net','coupled_to','before_fF','after_fF','change_fF','rerouted_partner'])
    w.writerows(records)
