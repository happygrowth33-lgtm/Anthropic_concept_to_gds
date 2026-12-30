"""Validate private NPU flash results and compare extracted 1 ns corners."""
from pathlib import Path
import csv,sys,re,subprocess,json,gzip,hashlib
from collections import Counter
folder=Path(__file__).resolve().parent
def check(*files):
    subprocess.run(['sha256sum','--check','--quiet',*map(str,files)],check=True)
def save(src,name):
    (folder/(name+'.gz')).write_bytes(gzip.compress(src.read_bytes(),mtime=0))
def stats(q,c):
    check(q/f'{c}.ok',q/f'{c}.lib.sha')
    src=q/f'{c}.log'
    raw=src.read_text()
    assert '[ERROR' not in raw and 'finished 0 peak' in raw and 'wires extracted again' not in raw
    values={k:float(v) for k,v in re.findall(r'^SIGNOFF asap7 npu_flash_end '+c+r' (\w+) ([-\d.]+)$',raw,re.M)}
    assert values['check_ps']==1000 and values['macros']==6 and values['power_idle_mw']>=0
    values['common_setup_ps']=min(values['setup_reg_ps'],values['setup_pins_rule_ps'])
    slew=re.findall(r'^OVER slew (\S+)\s+([\d.]+)\s+([\d.]+)\s+(-[\d.]+) \(VIOLATED\)',raw,re.M)
    assert len(slew)==values['slew_violations']
    paths={}
    for segment in raw.split('Startpoint: ')[1:]:
        if re.search(r'^Endpoint: .*output port',segment,re.M) or 'input port' in segment.splitlines()[0]:continue
        origin=segment.split()[0]
        endpoint=re.search(r'^Endpoint: (\S+)',segment,re.M)[1]
        kind=re.search(r'^Path Type: (\w+)',segment,re.M)[1]
        delay=re.search(r'^\s*([-\d.]+)\s+slack \(\w+\)',segment,re.M)
        if not delay or kind in paths:continue
        paths[kind]=dict(start=origin,end=endpoint,slack=float(delay[1]))
    for k,field in [('max','setup_reg_ps'),('min','hold_reg_wns_ps')]:
        # The standard report prints the worst path per group. I/O can hide an internal endpoint.
        if k not in paths:
            assert c!='TT'
            paths[k]=dict(start='',end='',slack=None)
        else:assert abs(paths[k]['slack']-values[field])<.11
    if c=='TT':
        assert values['common_setup_ps']==-219 and values['hold_reg_wns_ps']==-90.8
        assert values['setup_pins_rule_ps']==79.8 and values['clock_slew_at_macros_ps']==74
        assert len(slew)==171 and sum(pin.startswith('u_rd.l_d[') for pin,*_ in slew)==58
        assert paths['max']['start']==paths['min']['end']=='u_rd.lane[0].u_lane'
        assert paths['min']['start']==paths['max']['end']=='u_link'
    save(src,c)
    return dict(corner=c,metrics=values,paths=paths),slew
def collect(route,home,out):
    q=home/'flash-whole'
    check(route/'detail.ok',route/'grt.ok',q/'rcx.ok',q/'sources.ok',q/'archive.ok')
    if (q/'fill-archive.ok').exists():
        check(q/'fill-archive.ok')
        with subprocess.Popen(['zstd','-qdc',str(q/'6_1_fill.odb.zst')],stdout=subprocess.PIPE) as p:
            assert hashlib.file_digest(p.stdout,'sha256').hexdigest()==(q/'fill.ok').read_text().split()[0] and p.wait()==0
    else:check(q/'fill.ok')
    stage=Path((q/'folder').read_text().strip())
    base=stage/'results/asap7/npu_flash_end/base'
    txt=(route/'detail.log').read_text()
    counts=list(map(int,re.findall(r'DRT-0199\]\s+Number of violations = (\d+)\.',txt)))
    assert counts==[8785,3057,2572,5,0]
    assert 'Found 0 net violations.' in txt and 'Found 0 pin violations.' in txt and 'finished 0 peak' in txt
    assert not (route/'work/reports/asap7/npu_flash_end/base/5_route_drc.rpt').stat().st_size
    assert 'Grid::visitDbRows' in (home/'flash/fill.log').read_text()
    assert 'Placed 318267 filler instances.' in (q/'fill.log').read_text() and 'finished 0 peak' in (q/'fill.log').read_text()
    assert 'source /proj/flow/dp_bands.tcl' not in (q/'fill.log').read_text()
    assert 'Extract 29225 nets, 229779 rsegs, 229779 caps, 250650 ccs' in (q/'rcx.log').read_text()
    assert (base/'6_final.spef').stat().st_size>0
    save(route/'detail.log','detail.log');save(q/'fill.log','whole.log');save(q/'rcx.log','rcx.log')
    save(stage/'reports/asap7/npu_flash_end/base/6_finish.rpt','orfs.rpt')
    slots=[];viol=[]
    for tag in ('TT','FF','SS'):
        if not (q/f'{tag}.ok').exists():continue
        row,pins=stats(q,tag)
        slots.append(row)
        viol.extend([[tag,*v] for v in pins])
    assert slots and slots[0]['corner']=='TT'
    merged=(q/'gds.ok').exists()
    if merged:
        check(q/'gds.ok')
        assert (base/'6_final.gds').stat().st_size>0 and 'finished 0 peak' in (q/'gds.log').read_text()
        save(q/'gds.log','gds.log')
    hashes={}
    for f in [q/'rcx.ok',route/'detail.ok',*[q/(v['corner']+'.lib.sha') for v in slots]]+([q/'gds.ok'] if merged else []):
        for line in f.read_text().splitlines():
            h,path=line.split('  ',1)
            key=Path(path).name
            assert key not in hashes or hashes[key]==h
            hashes[key]=h
    result=dict(scope='R2 macro timing and OpenRCX SPEF, 1 GHz. Project acceptance pending.',corners=slots,hashes=hashes,
        drt=counts,antenna_nets=0,antenna_pins=0,fillers=318267,extracted_nets=29225,rc_segments=229779,couplings=250650,
        gds_merged=merged,top='npu_flash_end',orfs_setup_ps=-362.52,accepted=False)
    (folder/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    with (out/'NPU-flash-extracted-KO.csv').open('w',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['코너','내부 셋업 (ps)','공통 핀 셋업 (ps)','판정용 셋업 (ps)','내부 홀드 (ps)','전이 위반 수','부하 위반 수','매크로 클록 최대 (ps)','내부 셋업 출발 (보고 시)','도착','내부 홀드 출발 (보고 시)','도착'])
        for row in slots:
            data=row['metrics'];paths=row['paths']
            print(row['corner'],data['common_setup_ps'],data['hold_reg_wns_ps'],data['slew_violations'])
            w.writerow([row['corner'],*[data[k] for k in ('setup_reg_ps','setup_pins_rule_ps','common_setup_ps','hold_reg_wns_ps','slew_violations','cap_violations','clock_slew_at_macros_ps')],*[paths[k][p] for k in ('max','min') for p in ('start','end')]])
    with (out/'NPU-flash-slew-KO.csv').open('w',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(['코너','핀','기준 (ps)','측정 (ps)','여유 (ps)']);w.writerows(viol)
    print('ROUTED',counts,len(slots),merged)
if __name__=='__main__':collect(*map(Path,sys.argv[1:]))
