"""Bounds on ideal link-to-lane clock shifts from full SPEF timing at each corner."""
from pathlib import Path
from collections import Counter
import re, csv, gzip, json, hashlib, sys, math

here=Path(__file__).resolve().parent
limits={m['corner']:m['metrics'] for m in json.loads((here/'summary.json').read_text())['corners']}
def unpack(tag,src,dst):
    start,end=(src,dst) if tag=='outbound' else (dst,src)
    label=re.fullmatch(r'u_rd\.lane\[([0-3])\]\.u_lane/(.+)',start)
    assert label and end.startswith('u_link/'),(tag,src,dst)
    return int(label[1])

def analyze(folder,corner,reference=limits):
    log=folder/f'{corner}.log'
    for line in (folder/f'{corner}.ok').read_text().splitlines():
        digest,path=line.split('  ',1)
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==digest
    text=log.read_text()
    assert f'WINDOW_COMPLETE {corner}' in text and 'finished 0 peak' in text and '[ERROR' not in text
    data={}
    for mode,name in [('max','setup_reg_ps'),('min','hold_reg_wns_ps')]:
        value=float(re.search(rf'^SIGNOFF .* {name} ([-.0-9]+)$',text,re.M)[1])
        if reference is not None:
            assert value==reference[corner][name],(corner,mode,value)
        neg=re.findall(rf'^NEG {mode} ([-.0-9]+) (\S+) (\S+)$',text,re.M)
        assert len(neg)==int(re.search(rf'^NEG_TOTAL {mode} (\d+)$',text,re.M)[1])
        if neg:
            assert abs(min(float(e[0]) for e in neg)-value)<.051
        else:
            assert value>=0
        data[mode]={'all_negative':len(neg),'by_interface':Counter()}
        for val,src,dst in neg:
            label='other'
            if src.startswith('u_link/') and dst.startswith('u_rd.lane['):
                label='inbound'
            elif dst.startswith('u_link/') and src.startswith('u_rd.lane['):
                label='outbound'
            data[mode]['by_interface'][label]+=1
    io={}
    for tag in ['inbound','outbound']:
        targets={}
        for mode in ['max','min']:
            pts=re.findall(rf'^PAIR {tag} {mode} ([-.0-9]+) (\S+) (\S+)$',text,re.M)
            assert len(pts)==int(re.search(rf'^PAIR_TOTAL {tag} {mode} (\d+)$',text,re.M)[1])
            targets[mode]=set()
            for value,src,dst in pts:
                idx=unpack(tag,src,dst)
                assert dst not in targets[mode],(tag,mode,dst)
                targets[mode].add(dst)
                io.setdefault((idx,tag,mode),[]).append((float(value),src,dst))
        assert targets['max']==targets['min']
        if tag=='inbound':
            data['return_data_bits']=sum('/r_data[' in pin for pin in targets['max'])
            assert data['return_data_bits']==2048
    results=[]
    for idx in range(4):
        worst={}
        for name,tag,mode in [('out_setup','outbound','max'),('in_setup','inbound','max'),
                              ('out_hold','outbound','min'),('in_hold','inbound','min')]:
            paths=io[idx,tag,mode]
            value,src,dst=min(paths)
            worst[name]=dict(slack_ps=value,start=src,end=dst,endpoints=len(paths),
                             negative=sum(v<0 for v,s,t in paths))
        so,si,ho,hi=(worst[k]['slack_ps'] for k in ('out_setup','in_setup','out_hold','in_hold'))
        low=max(-so,-hi)
        high=min(si,ho)
        # x increases link arrival relative to a lane. Slacks move by +/- x.
        mid=(low+high)/2
        best=min(so+mid,si-mid,ho-mid,hi+mid)
        assert math.isclose(best,(high-low)/2,abs_tol=1e-8)
        results.append(dict(corner=corner,lane=idx,bounds=worst,lower_ps=round(low,5),upper_ps=round(high,5),
            setup_sum_ps=round(so+si,5),overlap=low<=high,best_ideal_slack_ps=round(best,5)))
    data['lanes']=results
    data['log_sha256']=hashlib.sha256(log.read_bytes()).hexdigest()
    return data

def main(folder,out):
    corners=['TT','FF','SS']
    data={k:analyze(folder,k) for k in corners}
    for n in range(4):
        for key in data['TT']['lanes'][n]['bounds']:
            assert len({data[c]['lanes'][n]['bounds'][key]['endpoints'] for c in corners})==1
    for k in corners:
        (here/f'window_{k}.log.gz').write_bytes(gzip.compress((folder/f'{k}.log').read_bytes(),mtime=0))
    doc=dict(scope='Per-lane clock-only feasibility, extracted 1000 ps, fixed data delays and clock slews. Other paths can tighten the bounds.',
        shift='Change in link arrival minus change in lane arrival, ps',corners=data)
    (here/'window.json').write_text(json.dumps(doc,indent=2)+'\n')
    with out.open('w',encoding='utf-8-sig',newline='') as fh:
        wr=csv.writer(fh)
        wr.writerow(['코너','레인','레인→링크 단자 수','링크→레인 단자 수','레인→링크 셋업 (ps)','링크→레인 셋업 (ps)','레인→링크 홀드 (ps)','링크→레인 홀드 (ps)','셋업 합계 (ps)','링크 상대 클록 조정 하한 (ps)','조정 상한 (ps)','클록만 조정 시 최선의 최소 여유 상한 (ps)','양방향 허용 구간 존재','셋업 제약이 가장 큰 레인 출력','셋업 제약이 가장 큰 레인 입력'])
        for c in corners:
            print(c,'negative internal setup/hold',data[c]['max'],data[c]['min'])
            for row in data[c]['lanes']:
                v=row['bounds']
                wr.writerow([c,row['lane'],v['out_setup']['endpoints'],v['in_setup']['endpoints'],
                    *[v[k]['slack_ps'] for k in ('out_setup','in_setup','out_hold','in_hold')],
                    row['setup_sum_ps'],row['lower_ps'],row['upper_ps'],row['best_ideal_slack_ps'],
                    '있음' if row['overlap'] else '없음',v['out_setup']['start'],v['in_setup']['end']])
                print(c,row['lane'],row['lower_ps'],row['upper_ps'],row['best_ideal_slack_ps'])
if __name__=='__main__':
    main(Path(sys.argv[1]),Path(sys.argv[2]))
