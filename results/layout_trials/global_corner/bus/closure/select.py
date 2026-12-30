"""Select exact measured FF failing paths and the 97 TT slow input pins."""
from pathlib import Path
import csv,sys,re,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from inputs import require,sha
from collections import defaultdict

def parse(folder):
    require(folder/'FF.ok')
    log=(folder/'FF.log').read_text()
    pairs=re.findall(r'^EDGE_SLACK min (-[\d.]+) (\S+) (\S+)$',log,re.M)
    targets={(a,b):float(time) for time,a,b in pairs}
    assert len(targets)==len(pairs)==14
    text=log.split('EDGE_CHECKS min\n')[1].split('EDGE_END min')[0]
    result=[]
    for part in text.split('Startpoint: ')[1:]:
        if 'slack (VIOLATED)' not in part:continue
        start=part.split()[0]
        end=re.search(r'^Endpoint: (\S+)',part,re.M)[1]
        slack=float(re.search(r'(-[\d.]+)\s+slack \(VIOLATED\)',part)[1])
        matches=[k for k,v in targets.items() if k[0].startswith(start+'/') and k[1].startswith(end+'/') and abs(v-slack)<.0002]
        assert len(matches)==1,(start,end,slack)
        a,b=matches[0]
        candidates=[]
        for line in part.split('data arrival time')[0].splitlines():
            row=re.search(r'^ +1\s+[\d.]+\s+[\d.]+\s+[\d.]+\s+[\d.]+\s+[\^v] (hold\d+)/Y \(BUFx2_ASAP7_75t_R\)',line)
            if row:candidates.append(row[1])
        assert candidates,(start,end)
        result.append(dict(start=a,end=b,slack_ps=targets[a,b],candidates=candidates))
    assert len(result)==len(targets)
    return result

def request(work,previous):
    cases=parse(work/'reference/sta')
    source=previous/'controls/sta'
    require(source/'TT.ok')
    bad={n:float(t) for n,t in re.findall(r'^GRT_OVER slew (\S+)\s+[\d.]+\s+([\d.]+)',(source/'TT.log').read_text(),re.M)}
    assert len(bad)==97
    d=work/'inventory'
    d.mkdir(exist_ok=True)
    assert not (d/'ok').exists()
    (d/'endpoints.json').write_text(json.dumps(dict(fast=cases,slow_pins=bad),indent=2)+'\n')
    with (d/'request.tsv').open('w') as f:
        for name in sorted({x for c in cases for x in c['candidates']}):f.write('hold\t'+name+'/Y\n')
        for x in bad:f.write('slew\t'+x+'\n')
        for name in ('hold41611','hold41596','hold41602','hold41610','hold41993','hold19337','hold41994','hold41794','hold41793'):
            f.write('enable\t'+name+'/Y\n')
    print(len(cases),len(set(x['start'] for x in cases)),len(bad))
if __name__=='__main__':request(*map(Path,sys.argv[1:]))
