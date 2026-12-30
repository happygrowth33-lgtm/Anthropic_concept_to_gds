"""Audit the 51st saved v4 report against both actual guide sets, with axis gaps in nm."""
import os,csv,json,hashlib,sys,itertools
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from marker_review import inspect,signals,parse,min_cover
if not __debug__:raise RuntimeError("Assertions required")
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(run,trial,dest):
    ref=run/'results/asap7/hbf_dat/base/route.guide'
    drc=run/'reports/asap7/hbf_dat/base'
    raw=[drc/f'5_route_drc.rpt-{k-1}.rpt' for k in [26,31,36,41,46,51]]
    groups=[parse(p.read_text()) for p in raw]
    prev,marks=groups[-2:]
    original,before=inspect(ref,marks)
    after,dist=inspect(trial,marks)
    changed={k for k in original if sorted(original[k])!=sorted(after[k])}
    assert marks.total()==9 and len(original)==14
    assert all(107432<=r[2][0]<=r[2][2]<=109432 and 110160<=r[2][1]<=r[2][3]<=276048 for r in marks)
    order=sorted(marks.elements(),key=lambda r:r[2][1])
    history=[Counter(k for r in g.elements() for k in signals(r)) for g in groups]
    recurring=Counter(k for g in history for k in g)
    info=[]
    with (dest/'HBF-DAT-v4-51-KO.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['위반 번호','종류','층','왼쪽 nm','아래 nm','오른쪽 nm','위 nm','신호망','원본 같은 층 가이드 거리 nm','93개 제거안 같은 층 가이드 거리 nm','가이드 변경','6개 보고서 중 등장 횟수','46차 동일 신호망 존재'])
        for j,r in enumerate(order,1):
            nets=signals(r)
            info.append(dict(site=j,rule=r[0],layer=r[1],box=r[2],nets=nets,modified=sorted(set(nets)&changed),
                             control_nm=before[r],trial_nm=dist[r],outside_both=all(d!=0 for d in dist[r])))
            for k,a,b in zip(nets,before[r],dist[r],strict=True):
                w.writerow([j,'단락' if r[0]=='Short' else '금속 간격',r[1],*r[2],k,
                    '같은 층 없음' if a is None else a,'같은 층 없음' if b is None else b,
                    '예' if k in changed else '아니요',recurring[k],'예' if history[-2][k] else '아니요'])
    uncovered=[r for r in order if not set(signals(r))&changed]
    payload=dict(pass_number=51,number=len(order),v4=True,approved=False,
             hashes={p.name:sha(p) for p in [*raw,ref,trial]},same_as_46=(prev&marks).total(),
             by_type=dict(Counter(r[0] for r in order)),modified_guides=sorted(changed),
             affected=len(order)-len(uncovered),uncovered=len(uncovered),
             passed_to_review=list(min_cover(uncovered)),review_all=list(min_cover(order)),
             outside_both_M6=sum(x['outside_both'] and x['layer']=='M6' for x in info),
             repeated_signals={n:recurring[n] for n in sorted(original) if recurring[n]>1},paired=info)
    print({k:v for k,v in payload.items() if k not in {'hashes','paired'}})
    assert not set(payload['passed_to_review'])&changed
    assert all(set(signals(r))&set(payload['passed_to_review']) for r in uncovered)
    (dest/'review.json').write_text(json.dumps(payload,indent=2)+'\n')
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
