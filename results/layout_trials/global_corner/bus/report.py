"""Package complete corner comparisons for the edge A global-route experiments."""
from pathlib import Path
import csv,json,sys,re
from inputs import require,sha,topology,timing,summarize
import collect
from verify import verify

here=Path(__file__).resolve().parent
evidence=here/'measured'
labels={'before':'기준 가이드','trim':'가이드 단축','cut':'버퍼 조정 1차','round2':'버퍼 조정 2차','hold':'홀드 여유 보완'}
corners=('TT','FF','SS')

def export_case(d):
    for pattern in ('*.tsv','*.log','*.json'):
        for f in sorted(d.glob(pattern)):
            if f.name in ['before-cells.tsv','after-cells.tsv']:continue
            name=f.name+('.gz' if f.stat().st_size>60000 else '')
            collect.export(f,evidence/d.name/name)

def write_csv(path,data):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        csv.writer(f,lineterminator='\n').writerows(data)

def report(bus,prior,libs,out,cases):
    collect.out=evidence/'sta'
    paths,links=topology(bus)
    require(bus/'dump.ok')
    require((prior/'fullchain/short.ok'))
    require(bus/'trim/short.ok')
    for name in ['links.tsv','paths.tsv']:
        assert sha(bus/name)==sha(bus/'trim'/name)
        collect.export(bus/name,evidence/(name+'.gz'))
    trim=json.loads((bus/'trim/delta.json').read_text())
    assert not any(x['new_overfull'] for x in trim['capacity'].values())
    changed={'before':set(),'trim':{r['bit'] for r in trim['changes']}}
    assert len(changed['trim'])==trim['changed_bits']
    removed={'before':{},'trim':{}}
    metadata={}
    export_case(bus/'trim')
    for case in cases[2:]:
        folder=bus/case
        check=verify(bus,prior,libs,case)
        assert json.loads((folder/'proof.json').read_text())==check
        plan=json.loads((folder/'delta.json').read_text())
        changed[case]={r['bit'] for r in plan['cuts']}
        removed[case]={r['bit']:len(r['removed_buffers']) for r in plan['cuts']}
        metadata[case]=dict(affected=len(changed[case]),removed=check['netlist']['removed_instances'],
            after=check['cells']['after'],before=check['cells']['before'],totals=plan['totals'],
            retained_pg_changes=check['cells']['retained_cell_master_orientation_position_pg_changes'])
        export_case(folder)
    supplies={}
    for case in cases[1:]:
        dst=bus/'supply'
        if not (dst/(case+'.ok')).exists():continue
        require(dst/(case+'.ok'))
        lines=(dst/(case+'.log')).read_text()
        expected=metadata[case]['after'] if case in metadata else metadata['cut']['before']
        matches=re.findall(r'^SUPPLY_AUDIT (before|after) (\d+) (\d+) (\d+) (\d+)$',lines,re.M)
        assert len(matches)==2 and 'SUPPLY_DONE' in lines and 'finished 0 peak' in lines
        for stage,number,pins,missing,wrong in matches:
            assert (int(number),int(pins),int(wrong))==(expected,2*expected,0)
            if stage=='after':assert int(missing)==0
        supplies[case]=dict(cells=expected,pins=expected*2,before_unassigned=int(matches[0][3]),after_unassigned=0,incorrect=0)
        collect.export(dst/(case+'.log'),evidence/case/'supply.log')
    summary=[['분석 단계','시험안','코너','점검 입력 수','블록 공통 셋업 WNS (ps)','블록 공통 셋업 TNS (ps)',
             '블록 자체 셋업 WNS (ps)','블록 홀드 WNS (ps)','블록 홀드 TNS (ps)','블록 전이 위반','블록 부하 위반','블록 팬아웃 위반',
             'f_d 공통 셋업 위반 (200 ps)','f_d 자체 셋업 위반 (500 ps)','f_d 홀드 위반',
             'f_d 공통 최악 셋업 (ps)','f_d 공통 셋업 TNS (ps)','f_d 최저 홀드 여유 (ps)','f_d 최악 입력','제거 버퍼 수',
             '기준 대비 셋업 개선 입력','기준 대비 셋업 악화 입력','기준 대비 새 홀드 위반 입력']]
    bitdata=[['코너','입력','SRAM 쓰기 핀','기준 버퍼 수','최종 시험 제거 수','기준 공통 셋업 (ps)','최종 공통 셋업 (ps)',
             '셋업 변화 (ps)','기준 자체 셋업 (ps)','최종 자체 셋업 (ps)','기준 홀드 (ps)','최종 홀드 (ps)','공통 셋업 위반','홀드 위반','비교 대상']]
    rows=[]
    for c in corners:
        slacks={};shared=None
        for case in cases:
            ref=prior/'fullchain' if case=='before' else bus/case
            folder=bus/case/'sta'
            vals,r,inps=timing(folder,c,paths)
            whole,raw=collect.measurement(folder,c,case)
            assert inps==raw and inps.pop('guided_odb')==sha(ref/'short.odb')
            if shared is None:shared=inps
            assert shared==inps,(case,c)
            for k in ('common_setup_ps','own_setup_ps','hold_ps','slew','cap','fanout'):
                assert r[k]==whole[k]
            assert r['total_negative_setup_ps']==whole['common_setup_tns_ps']
            assert r['total_negative_hold_ps']==whole['hold_tns_ps']
            assert 'set_input_delay' in (folder/'check.tcl').read_text()
            if case=='before' and (ref/'sta'/(c+'.ok')).exists():
                original=(ref/'sta'/(c+'.log')).read_text()
                require(ref/'sta'/(c+'.ok'))
                assert re.findall(r'^(?:worst slack|tns) .*',original,re.M)==re.findall(r'^(?:worst slack|tns) .*',(folder/(c+'.log')).read_text(),re.M)
            if case=='hold':
                revisited=set(json.loads((bus/case/'delta.json').read_text())['revisited'])
                assert all(vals[i]==slacks['round2'][i] for i in paths.keys()-revisited)
                assert all(vals[i]['min']>slacks['round2'][i]['min'] for i in revisited)
            comp=summarize(vals)
            assert r['common_setup_ps']<=comp['common_setup_ps']+.002
            assert r['hold_ps']<=comp['hold_ps']+.002
            slacks[case]=vals
            base=slacks['before']
            prev=slacks['trim'] if case not in ('before','trim') else base
            assert all(vals[i]==prev[i] for i in paths.keys()-changed[case]),(case,c,'other paths changed')
            def stats(src):
                return dict(faster=sum(vals[i]['max']>src[i]['max']+.001 for i in paths),
                            slower=sum(vals[i]['max']<src[i]['max']-.001 for i in paths),
                            new_hold_fail=sum(vals[i]['min']<0<=src[i]['min'] for i in paths),
                            new_common_fail=sum(vals[i]['max']<-300<=src[i]['max'] for i in paths))
            diff=stats(base)
            rows.append(dict(corner=c,variant=case,block=whole,bus=comp,vs_before=diff,vs_trim_if_eco=stats(prev)))
            summary.append(['전역 배선 RC 추정',labels[case],c,len(paths),r['common_setup_ps'],r['total_negative_setup_ps'],
                       r['own_setup_ps'],r['hold_ps'],r['total_negative_hold_ps'],r['slew'],r['cap'],r['fanout'],
                       comp['common_fail'],comp['own_fail'],comp['hold_fail'],comp['common_setup_ps'],comp['common_tns_ps'],
                       comp['hold_ps'],f"f_d[{comp['worst_input']}]",sum(removed[case].values()),diff['faster'],diff['slower'],diff['new_hold_fail']])
            print(case,c,'block',r['common_setup_ps'],r['hold_ps'],r['slew'],'bus',comp['common_fail'],comp['own_fail'],comp['hold_ps'],diff,flush=True)
        for i in sorted(paths):
            row=paths[i]
            v=slacks[cases[-1]][i];w=base[i]
            bitdata.append([c,f'f_d[{i}]',row['macro'].replace('\\','')+'/'+row['pin'],row['buffers'],removed[cases[-1]].get(i,0),
                       round(w['max']+300,5),round(v['max']+300,5),round(v['max']-w['max'],5),w['max'],v['max'],
                       w['min'],v['min'],int(v['max']<-300),int(v['min']<0),labels[cases[-1]]])
    assert len(bitdata)==6145 and len(summary)==3*len(cases)+1
    result=dict(scope='1 GHz edge A. Global route parasitics only. Direct whole-block common STA. Per f_d common slack derived by adding 300 ps to the native 500 ps input result. Hold uses native corner constraints.',
        reference='fullchain',latest=cases[-1],physical=metadata,supply_replay=supplies,checks=rows)
    (evidence/'timing.json').write_text(json.dumps(result,indent=2)+'\n')
    for label,data in [('timing',summary),('paths',bitdata)]:
        file=out/f'NPU-edge-A-{label}-KO.csv'
        write_csv(file,data)
        collect.export(file,evidence/(file.name+('.gz' if label=='paths' else '')))

if __name__=='__main__':
    cases=['before','trim','cut']+sys.argv[5:]
    report(*map(Path,sys.argv[1:5]),cases)
