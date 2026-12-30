"""Make a like-for-like corner comparison for private edge A routing trials."""
import re,json,sys,csv
from collections import Counter
from pathlib import Path
from balance import groups,sha,require,topology,timing,all_edges,all_measure,adjust,check,PITCH,room_for_bus
from slew import taps

def path_info(d,c,paths):
    src=d/'sta'
    data,record,manifest=timing(src,c,paths)
    assert manifest.pop('guided_odb')==sha(d/'short.odb')
    manifest.pop('check.tcl')
    log=(src/(c+'.log')).read_text()
    ctrl={}
    for mode,value,lane,pin in re.findall(r'^ENABLE_PATH (max|min) ([-\d.]+) f_v\[(\d)\] (\S+)$',log,re.M):
        assert pin.startswith(f'lane[{lane}].')
        k=int(lane),pin
        entry=ctrl.setdefault(k,{})
        assert mode not in entry
        entry[mode]=float(value)
    assert len(ctrl)==68 and all(len(v)==2 for v in ctrl.values())
    pins={name:[float(lim),float(actual)] for name,lim,actual in re.findall(
        r'^GRT_OVER slew (\S+)\s+([\d.]+)\s+([\d.]+)',log,re.M)}
    assert len(pins)==record['slew']
    pct=max([0]+[100*(a/l-1) for l,a in pins.values()])
    high=sum(a>l*1.10 for l,a in pins.values())
    record.update(slew_over_10pct=high,peak_slew_over_pct=round(pct,3),
        data_common_fail=sum(t['max']<-300 for t in data.values()),
        enable_common_fail=sum(t['max']<-80 for t in ctrl.values()),
        data_hold_ps=min(t['min'] for t in data.values()),enable_hold_ps=min(t['min'] for t in ctrl.values()))
    record['reported_slack_counts']={m:dict(sampled=int(n),negative=int(v)) for m,n,v in re.findall(
        r'^EDGE_PATHS (max|min) (\d+) (\d+)$',log,re.M)}
    return data,ctrl,record,manifest,pins

def verify_guide(q,base,src,space):
    d=json.loads((q/'delta.json').read_text())
    assert d['source']==sha(base/'short.odb')
    for x in ['inputs.sha256','saved.sha256','short.ok']:require(q/x)
    for x in ['links.tsv','paths.tsv','after.v','after-cells.tsv']:assert sha(base/x)==sha(q/x)
    assert 'BUS_DPL_OK' in (q/('signal.log' if q.name=='slew' else 'clock.log')).read_text()
    assert 'BUS_REOPENED' in (q/'eco_reopen.log').read_text()
    old=groups(q/'original.tsv');new=groups(q/'trial.tsv')
    expected=lambda z:{k:Counter(r) for k,r in z.items()}
    assert old.keys()==new.keys() and old=={k:src[k] for k in old}
    assert expected(new)==expected(groups(q/'reopened.tsv'))
    cost=all_measure(new,all_edges(old,space.shape),space)
    assert cost==d['cost'] and not any(x['new_overfull'] for x in cost.values())
    n=0
    for k,rows in new.items():
        assert sorted(taps(old[k]))==sorted(taps(rows))
        ends=[(r[4],r[7]-PITCH if r[0]==r[1] else r[5],int(r[0][1])) for r in taps(rows)]
        check(rows,ends);n+=len(ends)
    for rows in old.values():adjust(space,rows,1)
    for rows in new.values():adjust(space,rows,-1)
    assert space.min()>=0
    src.update(new)
    return dict(nets=len(new),taps=n,guides=sum(map(len,new.values())),new_overfull=0,
                netlist_changed=False,placement_changed=False)

def collect(work,bus,prior,out,variants):
    assert variants[:2]==['balanced','slew']
    p,_=topology(bus)
    phase=[bus/'controls']+[work/k for k in variants]
    proof=json.loads((work/'balanced/structure.json').read_text())
    for k,h in proof['hashes'].items():assert sha(work/'balanced'/k)==h
    assert proof['other_netlist_changes']==proof['retained_changes']==0
    space=room_for_bus(bus,prior)
    for tag,sign in [('original',1),('trial',-1)]:
        for rows in groups(work/'balanced'/(tag+'.tsv')).values():adjust(space,rows,sign)
    src=groups(work/'inventory/guides.tsv')
    audits={}
    for base,q in zip(phase[1:],phase[2:]):audits[q.name]=verify_guide(q,base,src,space)
    rows=[];references={};valid={};tt_slew={};hashes={}
    for q in phase:
        require(q/'short.ok')
        hashes[q.name]=sha(q/'short.odb')
        for c in ('TT','FF','SS'):
            data,ctrl,record,inputs,bad=path_info(q,c,p)
            if q==phase[0]:references[c]=(data,ctrl,inputs)
            before,control,baseline=references[c]
            assert baseline==inputs and set(ctrl)==set(control) and set(data)==set(before)
            if q.name=='balanced':
                assert data==before
                assert all(ctrl[k]==v for k,v in control.items() if k[0]<2)
            if q.name=='slew':assert ctrl==valid['balanced',c]
            valid[q.name,c]=ctrl
            if c=='TT':tt_slew[q.name]=bad
            rows.append(dict(variant=q.name,corner=c,**record))
            print('MEASURED',q.name,c,record['own_setup_ps'],record['common_setup_ps'],record['hold_ps'],record['slew'],record['slew_over_10pct'],flush=True)
    result=dict(scope='GRT RC estimate only, 1000 ps, 200 ps common pin budget. Native constraints retained separately. No detailed routing, final LEC or signoff.',
        hashes=hashes,structure=proof,guide_audit=audits,measurements=rows,tt_violations=tt_slew)
    out.mkdir(exist_ok=True,parents=True)
    (out/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    keys=['own_setup_ps','common_setup_ps','total_negative_setup_ps','hold_ps','total_negative_hold_ps','slew','slew_over_10pct',
          'peak_slew_over_pct','cap','fanout','data_common_fail','enable_common_fail','data_hold_ps','enable_hold_ps']
    labels={'controls':'이전 제어선 수정안','balanced':'셋업·홀드 보정','slew':'신호선 90개 단축','tree':'클록·신호선 추가 조정','upper':'신호선 3개 상층 배선'}
    with (out/'corners-KO.csv').open('w',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['전역배선 추정 단계','코너','자체 셋업 WNS (ps)','공통 셋업 WNS (ps)','공통 셋업 TNS (ps)','홀드 WNS (ps)','홀드 TNS (ps)','전이 위반 핀','10% 초과 핀','최대 초과율 (%)','용량 위반','팬아웃 위반','데이터 셋업 위반 (2048개)','제어 셋업 위반 (68개)','데이터 홀드 최소 (ps)','제어 홀드 최소 (ps)','DB SHA256'])
        for row in rows:w.writerow([labels[row['variant']],row['corner'],*[row[k] for k in keys],hashes[row['variant']]])
    with (out/'slew-KO.csv').open('w',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['TT 위반 핀','전이 한도 (ps)']+[labels[k]+' 위반값 (ps)' for k in tt_slew])
        for name in sorted(set().union(*tt_slew.values())):
            lim,={v[name][0] for v in tt_slew.values() if name in v}
            w.writerow([name,lim]+[v[name][1] if name in v else '한도 내' for v in tt_slew.values()])
if __name__=='__main__':collect(*map(Path,sys.argv[1:5]),sys.argv[5:])
