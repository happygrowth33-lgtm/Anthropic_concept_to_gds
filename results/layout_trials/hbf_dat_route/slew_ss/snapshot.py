"""Bind exported guides to the checked database, verified timing logs and timing model."""
import csv
import hashlib
import json
import shutil
from pathlib import Path
import sys
from path_check import run
from view import page

BASE=Path(__file__).parent
HISTORY=BASE.parent/'measured/edge_history'


def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def read(p):return json.loads(p.read_text())


def save(work,dest,output):
    dest.mkdir(exist_ok=True)
    timing=read(work/'timing.json')
    resource=read(work/'resources.json')
    plan=read(work/'plan.json')
    older=read(HISTORY/'timing.json')
    assert 'SS' in timing
    assert sha(work/'physical/trial.tsv')==plan['new_guide_plan_sha256']
    assert resource['saved']['changed_nets']==73 and resource['saved']['unchanged_nets']==94253
    assert resource['total']['increased_excess']==0
    rows=[]
    for k in ['TT','SS','FF']:
        for name,original in [('원본',older[k]['baseline']),('69개 변경',older[k]['modified']),('73개 변경',timing.get(k,{}).get('modified'))]:
            if original is None:continue
            v=original
            rows.append([k,name,int(v['slew_violations']),v['worst_slew_ps'],v['slew_margin_ps'],v['worst_slew_pin'],
                         v['common_setup_ps'],v['hold_ps'],v['common_setup_tns'],int(v['cap_violations']),int(v['fanout_violations'])])
        if k not in timing:continue
        v=timing[k]
        assert v['input_hashes_equal_except_guide_db'] and v['baseline']==older[k]['baseline']
        assert sha(work/f'check/{k}/probe.log')==v['trial_log_sha256']
        assert sha(HISTORY/f'ref/{k}.log')==v['original_log_sha256']
        assert read(work/f'check/{k}/{k}.json')['inputs']['guided_odb']==resource['trial_odb_sha256']
    for k in timing:
        d=dest/'check'/k
        d.mkdir(parents=True,exist_ok=True)
        for n in ['check.tcl','probe.log',k+'.json']:
            shutil.copyfile(work/'check'/k/n,d/n)
    for name in ('plan.json','resources.json','timing.json','plan.log','apply.log',
                 'original/slew.tsv','original/terminals.tsv','original/original.tsv','original/run.log',
                 'physical/original.tsv','physical/trial.tsv','physical/before.log','physical/run.log'):
        p=dest/name
        p.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(work/name,p)
    run(dest/'check/SS/probe.log',dest)
    with (dest/'HBF-DAT-73-KO.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['코너','가이드','전이 위반 수','최대 전이 (ps)','여유 (ps)','최악 핀','공통 셋업 (ps)','홀드 (ps)','공통 셋업 TNS (ps)','부하 위반 수','팬아웃 위반 수'])
        w.writerows(rows)
    page(dest,output/'HBF-DAT-73-KO.html')
    for item in ['HBF-DAT-73-KO.csv','HBF-DAT-SS-path-KO.csv']:
        shutil.copyfile(dest/item,output/item)
    print('SS_TRIAL',len(timing),sha(output/'HBF-DAT-73-KO.html'))


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    save(*map(Path,sys.argv[1:]))
