"""Join independent common-pin STA, parent DEF and SPEF to identify each failing TT slew."""
from pathlib import Path
from collections import Counter
import gzip,sys,re,json
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import measure

def scan(t,out):
    board=Path((t/'stage').read_text().strip())/'results/asap7/npu_flash_end/base'
    dest=root/'measured/trunk'
    for file in ('rules/TT.inputs','rules/TT.ok','route.ok','extract.ok','sta/TT.ok'):
        measure.verify(t/file)
    log=(t/'rules/TT.log').read_text()
    s=measure.stats(log,'npu_flash_end','TT')
    saved=json.loads((dest/'summary.json').read_text())
    actual=saved['corners']['TT']['metrics']
    assert all(actual[k]==s[k] for k in ('check_ps','setup_reg_ps','hold_reg_wns_ps','setup_in_ps','slew_violations','cap_violations'))
    assert 'COMMON_TT_DONE TT' in log and s['check_ps']==1000 and s['setup_pins_rule_ps']==123.2
    assert (s['setup_reg_ps'],s['hold_reg_wns_ps'],s['slew_violations'])==(11,18.7,171)
    zone=log.split('SLEW_DETAILS_START\n')[1].split('\nSLEW_DETAILS_END')[0]
    violations={p:tuple(map(float,(a,b,c))) for p,a,b,c in re.findall(r'^(\S+)\s+([\d.]+)\s+([\d.]+)\s+(-[\d.]+) \(VIOLATED\)',zone,re.M)}
    assert len(violations)==171
    match=re.findall(r'^OVER slew (\S+)\s+([\d.]+)\s+([\d.]+)\s+(-[\d.]+) \(VIOLATED\)',(t/'sta/TT.log').read_text(),re.M)
    assert len(match)==171 and set(violations)=={p for p,*_ in match}
    for pin,*abc in match:assert all(abs(a-float(b))<0.051 for a,b in zip(violations[pin],abc))
    assert measure.sha(board/'6_final.def')==saved['digests']['6_final.def']
    masters={}
    sites={}
    signals={}
    with (board/'6_final.def').open() as f:
        for line in f:
            if line.startswith('COMPONENTS '):break
        for line in f:
            if line.startswith('END COMPONENTS'):break
            if not line.startswith('    - '):continue
            name,cell=line.replace('\\','').split()[1:3]
            if cell.startswith(('DECAP','FILLER')):continue
            masters[name]=cell
        for line in f:
            if line.startswith('NETS '):break
        for line in f:
            if line.startswith('END NETS'):break
            if not line.startswith('    - '):continue
            net=line.split()[1]
            pins=[a+'/'+b for a,b in re.findall(r'\( (\S+) (\S+) \)',line.replace('\\',''))]
            for pin in pins:
                if pin in violations:
                    assert pin not in sites and len(pins)==2,(pin,pins[:3])
                    sites[pin]=net
                    signals[net]=set(pins)
    assert sites.keys()==violations.keys()
    assert measure.sha(board/'6_final.spef')==saved['digests']['6_final.spef']
    # Output ports are marked O in the SPEF, as are the cells driving them.
    # Identify a driver using only the direction of an instance pin.
    ids={}
    targets={}
    rc={}
    with (board/'6_final.spef').open() as f:
        for line in f:
            if line.startswith('*NAME_MAP'):break
        for line in f:
            if line.startswith('*PORTS'):break
            if not line.startswith('*'):continue
            k,v=line.split()
            ids[k]=v.replace('\\','')
            if ids[k] in signals:targets[k]=ids[k]
        assert len(targets)==len(signals)
        for line in f:
            if not line.startswith('*D_NET '):continue
            _,key,cap=line.split()
            if key not in targets:continue
            net=targets[key]
            pins=set()
            driver=None
            for line in f:
                if line.startswith('*CAP'):break
                if line.startswith('*P '):
                    pins.add('PIN/'+line.split()[1])
                if line.startswith('*I '):
                    _,label,io,_,kind=line.split()
                    inst,pin=label.split(':')
                    name=ids[inst]+'/'+pin
                    assert masters[ids[inst]]==kind
                    pins.add(name)
                    if io=='O':
                        assert not driver
                        driver=name
            assert pins==signals[net] and driver and net not in rc,(net,pins,signals[net])
            rc[net]=(driver,round(float(cap)*1000,6))
            if len(rc)==len(targets):break
    assert rc.keys()==signals.keys()
    rows=[]
    counts=Counter()
    kinds=Counter()
    for pin,(limit,value,slack) in violations.items():
        net=sites[pin]
        driver,cap=rc[net]
        sink,=signals[net]-{driver}
        port=pin.rsplit('/',1)[1]
        c={'A':'인버터 입력','D':'레지스터 입력','Y':'인버터 출력'}[port]
        kind=masters[driver.split('/')[0]].split('_ASAP7')[0]
        counts[port]+=1
        kinds[kind]+=1
        assert (port=='Y')==(driver==pin)
        rows.append([c,pin,net,driver,kind,sink,limit,value,slack,cap])
    print('SLEW',counts,kinds,'nets',len(rc),'worst',rows[0])
    result=dict(pin_counts=counts,driving_cells=kinds,nets=len(rc),worst_pin=rows[0][1],worst_slew_ps=rows[0][7],slack_ps=rows[0][8],log_sha256=measure.sha(t/'rules/TT.log'))
    measure.writecsv(out/'NPU-flash-slew-detail-KO.csv',['구분','위반 핀','신호망','구동 핀','구동 셀','수신 핀','기준 (ps)','전이 (ps)','여유 (ps)','SPEF 배선 용량 (fF)'],rows)
    for name,v in [('rules',s),('slew',result)]:
        (dest/(name+'.json')).write_text(json.dumps(v,indent=2)+'\n')
    (dest/'rules.log.gz').write_bytes(gzip.compress(log.encode(),mtime=0))
if __name__=='__main__':scan(*map(Path,sys.argv[1:]))
