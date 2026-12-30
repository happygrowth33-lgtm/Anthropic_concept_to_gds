"""Compare full-block clock variants at 1 GHz with identical libraries and constraints."""
import csv,gzip,sys,json,re,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from report import path_info
from balance import topology,require,sha
here=Path(__file__).resolve().parent
def inspect(p):
    log=(p/'TT.ram.log').read_text()
    assert 'finished 0 peak' in log and 'EST-0026' not in log and '[ERROR' not in log
    entries=re.findall(r'^RAM_SLEW (\S+) (\S+) ([\d.]+)',log,re.M)
    data={k.replace('\\',''):(n,float(v)) for n,k,v in entries}
    assert len(entries)==len(data)==31
    maximum=max(v for n,v in data.values())
    over=sum(v>100 for n,v in data.values())
    assert f'RAM_TOTAL 31 {over} {maximum}' in log
    return data,dict(total=31,over_100ps=over,worst_ps=maximum)
def report(parent,run,bus,out):
    last=run/'ram/split6f';mid=run/'b2_179_22'
    paths,_=topology(bus)
    dest=run/'leaves/review';dest.mkdir(exist_ok=True)
    measured=here/'measured';measured.mkdir(exist_ok=True)
    chips=[parent/'upper',run/'b2_179',mid,last]
    tags=['기존 신호 배선 수정안','클록 버퍼 1개 추가','공유 클록 M2 조정','SRAM 클록 분리']
    records=[];hashes={};common={};blocking={}
    for i,p in enumerate(chips):
        require(p/'short.ok')
        hashes[p.name]=sha(p/'short.odb')
        for c in (['TT','FF'] if i==1 else ['TT','FF','SS']):
            data,ctrl,row,inputs,viol=path_info(p,c,paths)
            if i==0:common[c]=inputs
            assert inputs==common[c]
            log=(p/'sta'/(c+'.log')).read_text()
            assert 'EST-0026' not in log and '[ERROR' not in log
            value=float(re.search(r'^GRT_ESTIMATE asap7 npu_edge_a '+c+r' clock_slew_at_macros_ps ([\d.]+)',log,re.M)[1])
            row.update(variant=p.name,corner=c,label=tags[i],macro_clock_slew_ps=value)
            row['macro_over_limit_TT']=bool(value>100) if c=='TT' else None
            if c=='TT':blocking[p.name]=viol
            records.append(row)
            (measured/f'{p.name}-{c}.log.gz').write_bytes(gzip.compress(log.encode(),mtime=0))
    indexed={(v['variant'],v['corner']):v for v in records}
    assert indexed['b2_179','FF']['hold_ps']<0
    src=[mid,run/'ram/upper',run/'ram/shift',last]
    parsed=[inspect(folder) for folder in src]
    assert [s['over_100ps'] for data,s in parsed]==[7,6,2,0]
    leaf=parsed[-1][1]
    for p in (mid,last):
        v=indexed[p.name,'TT']
        sample=parsed[0 if p==mid else -1][1]
        assert abs(sample['worst_ps']-v['macro_clock_slew_ps'])<.501
        t=(p/'TT.ram.log').read_text()
        tree=list(map(float,re.findall(r'^\s*([\d.]+)\s+([\d.]+) latency$',t,re.M)[0]))
        ref=list(map(float,re.findall(r'^GRT_ESTIMATE asap7 npu_edge_a TT tree_(?:min|max)_ps ([\d.]+)',(p/'sta/TT.log').read_text(),re.M)))
        assert len(ref)==2 and max(abs(x-y) for x,y in zip(tree,ref))<.006
    for c in ('TT','FF','SS'):assert indexed[last.name,c]['hold_ps']>=0
    t=indexed[last.name,'TT']
    assert t['common_setup_ps']>0 and t['cap']==t['fanout']==t['slew_over_10pct']==0 and t['slew']<=2
    assert indexed[last.name,'FF']['slew']==0 and t['macro_clock_slew_ps']<=100 and leaf['over_100ps']==0
    check=run/'leaves/drt'
    require(check/'check.ok')
    assert 'VERIFIED_LEAVES 64980 2 4' in (check/'check.log').read_text()
    summary=dict(scope='Full-block STA with global-route RC estimates, 1000 ps, common 200 ps I/O rule. No final acceptance.',
            measurements=records,hashes=hashes,tt_violations=blocking,leaf=leaf,stages=[s for data,s in parsed],
            pins=31,checked_guides=12550,checked_taps=1995,checked_nets=987,instances=64980)
    dest.joinpath('summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n')
    shutil.copyfile(dest/'summary.json',measured/'summary.json')
    for f in ['check.log','merged.tsv']:
        (measured/(f+'.gz')).write_bytes(gzip.compress((check/f).read_bytes(),mtime=0))
    for p in [mid,run/'ram/shift',last]:
        for f in ['trial.tsv','delta.json','add.tsv','location.txt','cell.txt','resize.txt','TT.ram.log','original.tsv']:
            if (p/f).exists():shutil.copyfile(p/f,measured/(p.name+'-'+f))
    with (out/'NPU-edge-A-clocks-KO.csv').open('w',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['전역 배선 추정안','코너','공통 셋업 (ps)','자체 셋업 (ps)','홀드 (ps)','전이 위반 수','10% 초과','매크로 클록 최대 (ps, 반올림)','부하 위반','팬아웃 위반'])
        for v in records:w.writerow([v[key] for key in ['label','corner','common_setup_ps','own_setup_ps','hold_ps','slew','slew_over_10pct','macro_clock_slew_ps','cap','fanout']])
    with (out/'NPU-edge-A-SRAM-KO.csv').open('w',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['SRAM 핀','원래 분기','최종 시험 분기','수정 전 TT (ps)','배선 변경 (ps)','구동 버퍼 변경 (ps)','분기 분리 후 (ps)','100 ps 초과 여부'])
        for k in sorted(parsed[0][0]):
            values=[d[k] for d,_ in parsed]
            w.writerow([k+'/clk',values[0][0],values[-1][0],*[v[1] for v in values],'초과' if values[-1][1]>100 else '이내'])
    for v in records[-3:]:print('FINAL_ESTIMATE',v['corner'],v['common_setup_ps'],v['own_setup_ps'],v['hold_ps'],v['slew'],v['macro_clock_slew_ps'])
if __name__=='__main__':report(*map(Path,sys.argv[1:]))
