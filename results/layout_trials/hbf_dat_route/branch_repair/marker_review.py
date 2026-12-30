"""Locate v4 DRC boxes in the original guide file and the isolated SRAM trials."""
from pathlib import Path
from collections import Counter,defaultdict
import hashlib
import sys
import csv
import json
import itertools

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
from route_markers import parse,signals,min_cover


def inspect(path,rows):
    wanted={k for r in rows for k in signals(r)}
    guides={}
    with path.open() as fp:
        for line in fp:
            name=line.strip()
            if name not in wanted:continue
            assert name not in guides and next(fp).strip()=='('
            guides[name]=[]
            for text in fp:
                if text.strip()==')':break
                x,y,u,v,l=text.split()
                guides[name].append((l,*map(int,(x,y,u,v))))
    assert wanted==guides.keys()
    def gap(row,name):
        a,b,c,d=row[2]
        values=[max(0,x-c,y-d,a-u,b-v) for lyr,x,y,u,v in guides[name] if lyr==row[1]]
        return min(values) if values else None
    return guides,{r:tuple(gap(r,k) for k in signals(r)) for r in rows}


def report(run,initial,modified,out):
    out.mkdir(parents=True,exist_ok=True)
    base=run/'reports/asap7/hbf_dat/base'
    def read(k):return base/('5_route_drc.rpt-'+str(k-1)+'.rpt')
    prev=parse(read(41).read_text())
    curr=parse(read(46).read_text())
    assert prev.total()==curr.total()==11
    assert Counter((r[0],r[1]) for r in curr.elements())=={('Short','M6'):8,('Metal Spacing','M2'):3}
    pre,old=inspect(initial,curr)
    post,new=inspect(modified,curr)
    edited={k for k in pre if sorted(pre[k])!=sorted(post[k])}
    seq=sorted(curr.elements(),key=lambda r:r[2][1])
    summary=dict(pass_number=46,box_count=len(seq),repeated=(prev&curr).total(),
                 covered=sum(bool(edited.intersection(signals(r))) for r in seq),
                 changed_nets=sorted(edited),named_nets=len(pre),
                 outside_both_before=sum(all(t!=0 for t in old[r]) for r in seq if r[0]=='Short'),
                 outside_both_after=sum(all(t!=0 for t in new[r]) for r in seq if r[0]=='Short'),
                 candidate_cover=list(min_cover([r for r in seq if not edited.intersection(signals(r))])),
                 report_sha256={read(k).name:hashlib.sha256(read(k).read_bytes()).hexdigest() for k in (41,46)})
    print(summary)
    (out/'original-pass46.json').write_text(json.dumps(summary,indent=2)+'\n')
    with (out/'HBF-DAT-v4-46-KO.csv').open('w',encoding='utf-8-sig',newline='') as fp:
        w=csv.writer(fp,lineterminator='\n')
        w.writerow(['원본 반복','위반 번호','종류','층','왼쪽 nm','아래 nm','오른쪽 nm','위 nm','신호망',
                    '원본 가이드 거리 nm','시험 가이드 거리 nm','가이드 변경','41차와 위치·신호 동일'])
        for i,r in enumerate(seq,1):
            for k,x,y in zip(signals(r),old[r],new[r],strict=True):
                w.writerow([46,i,'단락' if r[0]=='Short' else '간격',r[1],*r[2],k,
                            '같은 층 없음' if x is None else x,'같은 층 없음' if y is None else y,
                            '예' if k in edited else '아니요','예' if r in prev else '아니요'])


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    report(*map(Path,sys.argv[1:]))
