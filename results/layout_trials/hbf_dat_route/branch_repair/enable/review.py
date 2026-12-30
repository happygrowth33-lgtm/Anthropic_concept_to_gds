"""Admission check for a detailed-route experiment, with all signoff gates kept separate."""
import csv
import hashlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
CORNERS=('SS','FF','TT')


def load(p):return json.loads(p.read_text())


def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def review(work,reference,output):
    history=load(reference/'timing.json')
    physical=load(work/'resources.json')
    actual=load(work/'driver/resources.json')
    assert physical['removed']==93 and physical['total_nets']==14
    assert physical['increased_overflow']==0 and physical['before']==physical['after']
    assert actual['parent_odb_sha256']==physical['trial_odb_sha256']
    assert actual['identical_guides'] and actual['cell_changes']==17 and actual['matched_pins']==37
    assert actual['saved']['placement_checked'] and actual['earlier_buffers_removed']==93
    assert sha(work/'driver/apply/drive.odb')==actual['trial_odb_sha256']
    assert physical['saved']['trial_guide_sha256']==actual['saved']['trial_guide_sha256']
    for variant in (work,work/'driver'):
        proofs=load(variant/'sat/summary.json')
        assert set(proofs)==set(CORNERS) and all(p['proof']=='SAT verified' for p in proofs.values())
    log=(work/'preflight/run.log').read_text()
    assert 'HBF_DETAIL_INPUT 87 183 1671' in log and 'finished 0 peak' in log and '[ERROR' not in log
    data={}
    detailed=[]
    matrix=[]
    for c in CORNERS:
        sub=work/'driver/check'/c
        result=load(sub/'result.json')
        x,y=result['baseline'],result['modified']
        assert history[c]['modified']==x and history[c]['trial_sha256']==result['before_sha256']
        assert result['corner']==c and result['trial_sha256']==sha(sub/'probe.log')
        assert load(sub/(c+'.json'))['inputs']['guided_odb']==actual['trial_odb_sha256']
        assert all(y[key]==0 for key in ('slew_violations','cap_violations','fanout_violations','own_hold_tns'))
        assert y['hold_ps']>=x['hold_ps'] and y['hold_ps']>0
        assert y['common_setup_ps']>=x['common_setup_ps'] and y['common_setup_tns']>=x['common_setup_tns']
        if c=='SS':assert y['common_setup_ps']>x['common_setup_ps'] and y['common_setup_tns']>x['common_setup_tns']
        else:assert y['common_setup_ps']>0
        with (sub/'endpoints.csv').open() as fp:rows=list(csv.DictReader(fp))
        assert len(rows)==len({r['target'] for r in rows})==97
        for tag,n in [('address',88),('enable',9)]:
            subset=[r for r in rows if r['type']==tag]
            assert len(subset)==n
            for k in ['setup','hold']:
                prev=result[tag][k]
                vals=[float(v[k+'_ps']) for v in subset]
                assert (min(vals),sum(u<0 for u in vals),n)==(prev['worst'],prev['failed'],prev['covered'])
                if tag=='address' and k=='setup':assert prev['failed']<=history[c]['setup_endpoints']
                else:assert min(vals)>0
        assert sum(r['target'].endswith('/re') for r in rows)==8
        for r in rows:
            kind='주소' if r['type']=='address' else '읽기 활성화' if r['target'].endswith('/re') else '유효 신호 레지스터'
            detailed.append([c,kind,r['target'],r['setup_ps'],r['hold_ps'],'미달' if min(float(r[k]) for k in ('setup_ps','hold_ps'))<0 else '충족'])
        matrix.append([c,x['common_setup_ps'],y['common_setup_ps'],y['common_setup_tns'],y['hold_ps'],y['slew_violations'],
                       y['cap_violations'],y['fanout_violations'],result['address']['setup']['failed'],result['address']['setup']['worst'],
                       result['address']['hold']['worst'],result['enable']['setup']['worst'],result['enable']['hold']['worst']])
        data[c]=result
    output.mkdir(parents=True,exist_ok=True)
    def dump(name,header,rows):
        with (output/name).open('w',encoding='utf-8-sig',newline='') as fp:
            w=csv.writer(fp,lineterminator='\n')
            w.writerow(header)
            w.writerows(rows)
    dump('HBF-DAT-93-pins-KO.csv',['조건','구분','도착 핀','셋업 여유 (ps)','홀드 여유 (ps)','1 GHz 기준'],detailed)
    dump('HBF-DAT-93-KO.csv',['조건','이전 블록 셋업 (ps)','블록 셋업 (ps)','블록 셋업 TNS (ps)','블록 홀드 (ps)',
         '전이 위반','부하 위반','팬아웃 위반','주소 셋업 미달 수','주소 최소 셋업 (ps)','주소 최소 홀드 (ps)',
         '읽기 활성화 분기 최소 셋업 (ps)','읽기 활성화 분기 최소 홀드 (ps)'],matrix)
    summary=dict(stage='Global-route estimate only, eligible for a separate detailed-route trial',
                 trial_odb_sha256=actual['trial_odb_sha256'],estimates=data)
    (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print('DETAIL_ELIGIBLE',actual['trial_odb_sha256'],matrix)


if __name__=='__main__':
    if not __debug__:raise ValueError('enable assertions')
    review(*map(Path,sys.argv[1:]))
