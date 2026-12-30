"""Track completed passes and surviving marker geometry on the unmodified v4 route."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from route_markers import parse,signals,min_cover

PROTECTED={'VSS','VDD','clk','rst_n'}


def skipped(text):
    """Only the router can certify that a missing iteration was skipped."""
    return [int(i) for i in re.findall(r'^\[INFO DRT-0200\]\s+Skipping iteration (\d+)\s*$',text,re.M)]


def rounds(text):
    parts=re.split(r'\[INFO DRT-0195\] Start (\d+)\w\w [^\n]*iteration\.',text)[1:]
    result={}
    for num,body in zip(parts[::2],parts[1::2]):
        index=int(num)
        if index<25: continue
        found=re.search(r'DRT-0199\]\s+Number of violations = (\d+)\.',body)
        if not found:continue
        total=int(found[1])
        header=re.search(r'^Viol/Layer +([^\n]+)\n',body,re.M)
        rules=Counter()
        layers=Counter()
        if header:
            names=header[1].split()
            for line in body[header.end():].splitlines():
                fields=line.split()
                if len(fields)<=len(names) or not all(x.isdigit() for x in fields[-len(names):]):break
                data=dict(zip(names,map(int,fields[-len(names):])))
                rules[' '.join(fields[:-len(names)])]+=sum(data.values())
                layers.update(data)
        if sum(rules.values())!=total and index==int(parts[-2]):continue
        assert sum(rules.values())==sum(layers.values())==total
        assert index not in result
        result[index]=dict(pass_number=index+1,count=total,rules=dict(rules),layers=dict(layers))
    missing=[i for i in skipped(text) if 25 <= i <= max(result)]
    assert not set(missing).intersection(result)
    assert sorted([*result,*missing])==list(range(25,max(result)+1))
    assert result[25]['count']==34
    return result


def snapshot(run,out):
    log=run/'flow.log'
    raw=log.read_text()
    hist=rounds(raw)
    src=run/'reports/asap7/hbf_dat/base'
    changed={r['net'] for r in csv.DictReader((HERE/'measured/routes.csv').open())}
    assert len(changed)==69
    marks={}
    files={}
    for idx,v in hist.items():
        f=src/f'5_route_drc.rpt-{idx}.rpt'
        if not f.is_file():continue
        data=f.read_bytes()
        group=parse(data.decode())
        assert group.total()==v['count']
        assert Counter(r[1] for r in group.elements())==Counter(v['layers'])
        assert sum(n for k,n in group.items() if k[0]=='Short')==v['rules'].get('Short',0)
        marks[idx]=group
        files[f.name]=hashlib.sha256(data).hexdigest()
    assert 25 in marks
    init=marks[25]
    detail=[]
    records=[]
    previous=None
    for idx,bag in marks.items():
        values=list(bag.elements())
        candidate=[]
        matched=shorts=on_edge=0
        overlap=bag&init
        for row in sorted(values,key=lambda e:(e[2][1],e[2][0],e[0],e[3])):
            rule,layer,(x1,y1,x2,y2),names=row
            # Never turn supply, clock or reset nets into repair suggestions.
            nets=tuple(k for k in signals(row) if k not in PROTECTED)
            if nets:candidate.append((rule,layer,row[2],tuple('net:'+k for k in nets)))
            touched=sorted(changed.intersection(nets))
            if touched:
                matched+=1
                if rule=='Short':shorts+=1
            edge=(107432<=x1<=x2<=109432 and 110160<=y1<=y2<=276048)
            on_edge+=int(edge)
            same=int(overlap[row]>0)
            overlap[row]-=same
            records.append([idx+1,rule,layer,x1,y1,x2,y2,' '.join(names),' '.join(touched),int(edge),same])
        cover=min_cover(candidate)
        detail.append(dict(pass_number=idx+1,count=len(values),same_as_26=(bag&init).total(),
            same_as_previous=(bag&previous).total() if previous is not None else None,
            on_sram_edge=on_edge,shorts=hist[idx]['rules'].get('Short',0),with_changed_signal=matched,
            shorts_with_changed_signal=shorts,review=list(cover),without_signal=len(values)-len(candidate)))
        previous=bag
    out.mkdir(exist_ok=True,parents=True)
    payload=dict(scope='Unmodified v4 only. Incident guide edits do not establish DRC clearance.',
             registered_passes=list(hist.values()),reports=files,locations=detail,
             skipped_passes=[i+1 for i in skipped(raw) if i>=25])
    (out/'progress.json').write_text(json.dumps(payload,indent=2)+'\n')
    with (out/'locations.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['pass','rule','layer','x1_nm','y1_nm','x2_nm','y2_nm','sources',
                    'modified_net_names','sram_edge_1um','exact_match_pass26'])
        w.writerows(records)
    print(hist[max(hist)])
    print(detail[-1])
    return payload


if __name__=='__main__':
    if not __debug__:raise ValueError('requires assertions')
    snapshot(Path(sys.argv[1]),Path(sys.argv[2]))
