"""Relate the OpenROAD iteration 40 report to the actual placement input, without moving cells."""
import csv,json,hashlib,gzip,sys,re
from collections import Counter,defaultdict
from pathlib import Path
from markers import parse,signals,HERE


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_tsv(file):
    with file.open() as fp:return list(csv.DictReader(fp,delimiter='\t'))


def run(drt,area,out):
    out.mkdir(exist_ok=True)
    log=(drt/'detail.log').read_text()
    chunks=re.split(r'\[INFO DRT-0195\] Start (\d+)\w\w [^\n]*iteration\.',log)[1:]
    numbers=[]
    for n,part in zip(chunks[::2],chunks[1::2]):
        matches=re.findall(r'DRT-0199\]\s+Number of violations = (\d+)\.',part)
        if not matches:break
        assert len(matches)==1 and int(n)==len(numbers)
        numbers.append(int(matches[0]))
        if int(n)==41:
            assert re.search(r'Viol/Layer\s+M2\s+Short\s+4\s+\[INFO',part)
            break
    assert len(numbers)==42 and numbers[-7:]==[4]*7 and numbers[0]==16406
    edited={r['net'].replace('\\','') for r in read_tsv(HERE.parent/'measured/npu_edge_b/capacity/trial.tsv')}
    assert len(edited)==31
    pins=defaultdict(list)
    for r in read_tsv(area/'pins.tsv'):
        pins[r['net']].append(r)
    witnesses={}
    tables=[]
    records=[]
    last=Counter()
    for index in range(5,41,5):
        name=f'5_route_drc.rpt-{index}.rpt'
        raw=(drt/'work/reports/asap7/npu_edge_b/base'/name).read_bytes()
        (out/(name+'.gz')).write_bytes(gzip.compress(raw,mtime=0))
        bag=parse(raw.decode())
        assert bag.total()==numbers[index]
        tables.append(dict(pass_id=index+1,report_iteration=index,sha256=digest(raw),count=bag.total(),
                           prior_match=(last&bag).total(),by_type=dict(Counter(k[0] for k in bag.elements()))))
        last=bag
        for key in bag:
            witnesses.setdefault(key,[]).append(index+1)
    all_names={n for key in last for n in signals(key)}
    assert len(all_names)==8 and sorted(all_names)==sorted(pins) and all(len(p)==2 for p in pins.values())
    for key in sorted(last):
        kind,layer,(x,y,u,v),nets=key
        assert (kind,layer)==('Short','M2') and len(nets)==2
        info=[]
        for n in signals(key):
            def distance(pt):
                a,b=int(pt['x']),int(pt['y'])
                return max(0,x-a,a-u)+max(0,y-b,b-v)
            pt=min(pins[n],key=distance)
            info.append(dict(net=n,nearest_pin=pt['inst']+'/'+pt['pin'],distance_nm=distance(pt),guide_edited=n in edited))
        info.sort(key=lambda r:r['distance_nm'])
        records.append(dict(box_nm=[x,y,u,v],same_in_passes=witnesses[key],pins=info,candidate=info[1]['net']))
    bounds=[op(r['box_nm'][i] for r in records) for i,op in enumerate([min,min,max,max])]
    assert bounds==[233671,720,234311,2520]
    sha_before=(area/'inputs.sha').read_text().splitlines()[0][:64]
    expected,=[v for k,v in json.loads((drt/'inputs.json').read_text()).items() if k.endswith('/capacity/short.odb')]
    assert sha_before==expected
    for f in ('pins.tsv','guides.tsv','cells.tsv','run.log','names.txt'):
        (out/f).write_bytes((area/f).read_bytes())
    assert 'EDGE_WINDOW 8 154' in (area/'run.log').read_text()
    report=dict(approved=False,pass_totals=numbers,reports=tables,source_odb=expected,latest_report_pass=41,
                latest_checked_pass=42,latest_counts={'M2 Short':4},bounds_nm=bounds,boxes=records,
                scope='Pass numbers start at one. Pass 42 confirms four M2 shorts. Coordinates come from pass 41. Candidates ranked by the larger distance to the nearer fixed pin using Manhattan distance to the box. No wire edits or timing credit.')
    (out/'shorts.json').write_text(json.dumps(report,indent=2)+'\n')
    with (out/'NPU-edge-B-42-KO.csv').open('w',encoding='utf-8-sig',newline='') as fp:
        writer=csv.writer(fp)
        writer.writerow(['검사 회차','재검사 위반','좌표 보고서 회차'])
        for i,n in enumerate(numbers,1):
            writer.writerow([i,n,i if i>1 and (i-1)%5==0 else ''])
    for r in records:
        print(r['box_nm'],r['same_in_passes'],[(d['net'],d['nearest_pin'],d['distance_nm'],d['guide_edited']) for d in r['pins']])
    print('EDGE',len(numbers),bounds)


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
