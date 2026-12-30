"""Package matched physical diagnostics, tri-corner slack maps and raw evidence."""
from pathlib import Path
import json
import sys
import csv
import shutil
from compare_bus import compare,CORNERS
from equivalence import digest

top=Path(__file__).resolve().parent


def load(p):return json.loads(p.read_text())


def put(where,path,obj):
    (where/path).write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n')


def save_set(prior,work,dest,versions):
    for stage,loc in versions.items():
        text=load(loc/'timing.json')
        assert set(text)==set(CORNERS)
        for c in CORNERS:
            info,raw=compare(prior,loc,c)
            assert info==text[c]
            if stage=='drive':
                assert digest(loc/'check'/c/'check.tcl')==digest(work/'check'/c/'check.tcl')
                assert load(loc/'check'/c/(c+'.json'))['run']==load(work/'check'/c/(c+'.json'))['run']
        for s in ['timing.json','endpoints.csv','resources.json',*[str(p.relative_to(loc)) for p in (loc/'sat').iterdir()],
                  *[f'check/{c}/{file}' for c in CORNERS for file in ('check.tcl','probe.log',c+'.json')]]:
            p=dest/stage/s
            p.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(loc/s,p)
        paths=['choices.json','nets.txt','export/terminals.tsv','export/original.tsv','export/run.log',
               'physical/before.log','physical/run.log','physical/chains.tsv','physical/original.tsv',
               'physical/trial.tsv','physical/plan.json'] if stage=='eco' else [
               'changes.tsv','initial.tsv','missing.log','pick.txt','run.log','trees.tsv','pins.tsv','rows.tsv','preflight/run.log','apply/run.log','apply/change.log']
        for s in paths:
            p=dest/stage/s
            p.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(loc/s,p)
    base=dest/'reference'
    base.mkdir(exist_ok=True)
    shutil.copyfile(prior/'address'/'branches.csv',base/'branches.csv')
    for c in CORNERS:
        (base/c).mkdir(exist_ok=True)
        for k in ['check.tcl','probe.log',c+'.json']:
            shutil.copyfile(prior/'address'/c/k,base/c/k)


def deliver(prior,work,out,include_drive):
    versions={'eco':work}
    if include_drive:versions['drive']=work/'driver17'
    dest=top/'measured'
    save_set(prior,work,dest,versions)
    plan=load(work/'resources.json')
    bundle={}
    by_corner=[]
    all_pins=[]
    for key,loc in versions.items():
        obj=load(loc/'timing.json')
        with (loc/'endpoints.csv').open() as fp:rows=list(csv.DictReader(fp))
        assert len(rows)==3*88
        label='버퍼 82개 제거' if key=='eco' else '구동 셀 17개 추가 조정'
        bundle[key]={'label':label,'timing':obj,'pins':{}}
        for c in CORNERS:
            vals=[r for r in rows if r['corner']==c]
            assert len(vals)==88 and len({v['pin'] for v in vals})==88
            cells=[]
            for v in vals:
                cells.append([int(v['bit']),int(v['bank']),int(v['column']),float(v['after_setup']),float(v['after_hold'])])
                all_pins.append([label,c,v['bit'],v['bank'],v['column'],v['before_setup'],v['after_setup'],v['before_hold'],v['after_hold'],v['pin']])
            bundle[key]['pins'][c]=cells
            item=obj[c]
            x=item['modified']
            if key=='eco':
                y=item['baseline']
                by_corner.append(['기준 73개 신호망 수정',c,y['common_setup_ps'],y['common_setup_tns'],y['hold_ps'],item['before_target'],
                            '','','','',y['slew_violations'],y['cap_violations'],y['fanout_violations']])
            by_corner.append([label,c,x['common_setup_ps'],x['common_setup_tns'],x['hold_ps'],item['target'],
                       item['bus_setup_ps'],item['bus_hold_ps'],item['setup_endpoints'],item['hold_endpoints'],
                       x['slew_violations'],x['cap_violations'],x['fanout_violations']])
    def table(name,head,rows):
        with (dest/name).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,lineterminator='\n')
            w.writerow(head)
            w.writerows(rows)
        shutil.copyfile(dest/name,out/name)
    table('HBF-DAT-SRAM-KO.csv',['시험 단계','코너','주소 비트','뱅크','열','기준 셋업 (ps, 1번만 측정)','셋업 (ps)',
          '기준 홀드 (ps, 1번만 측정)','홀드 (ps)','SRAM 핀'],all_pins)
    table('HBF-DAT-SRAM-corners-KO.csv',['시험 단계','코너','공통 셋업 WNS (ps)','공통 셋업 TNS (ps)','홀드 WNS (ps)',
          '뱅크 1, 열 3, 주소 1 셋업 (ps)','주소 최소 셋업 (ps)','주소 최소 홀드 (ps)','주소 셋업 미달 수',
          '주소 홀드 미달 수','전이 위반','부하 위반','팬아웃 위반'],by_corner)
    data=dict(stages=bundle,chains=plan['chains'],before=plan['old_edges'],after=plan['new_edges'])
    template=(top/'report.html').read_text()
    assert template.count('/*PAYLOAD*/')==1
    page=template.replace('/*PAYLOAD*/',json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('</','<\\/'))
    (out/'HBF-DAT-SRAM-KO.html').write_text(page)
    files={str(p.relative_to(dest)):digest(p) for p in sorted(dest.rglob('*')) if p.is_file() and p.name!='SHA256.json'}
    put(dest,'SHA256.json',files)
    print('PUBLISHED',len(files),len(all_pins),list(bundle))


if __name__=='__main__':
    if not __debug__:raise ValueError('enable assertions')
    deliver(*map(Path,sys.argv[1:4]),'--drive' in sys.argv[4:])
