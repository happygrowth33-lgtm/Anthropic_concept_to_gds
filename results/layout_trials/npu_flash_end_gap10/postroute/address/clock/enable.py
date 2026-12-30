"""Cross-check sampled clock-enable paths against the routed parent netlist and SPEF."""
from pathlib import Path
from collections import defaultdict
import gzip, json, re, sys
from functools import lru_cache
here=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(here))
import measure
from parasitics import read_spef

def check(folder,output):
    evidence=here/'measured'
    description=json.loads((evidence/'valid.json').read_text())
    log=gzip.decompress((evidence/'valid/screen_TT.log.gz').read_bytes())
    import hashlib
    assert hashlib.sha256(log).hexdigest()==description['screen']['log_sha256']
    target=re.findall(r'^NEG max ([-0-9.]+) u_link/xs\[37\] (\S+/ENA)$',log.decode(),re.M)
    assert len(target)==4
    ends={s:float(t) for t,s in target}
    text=(folder/'6_final.v').read_text()
    cells={}
    gates={}
    loads=defaultdict(list)
    for typ,inst,body in re.findall(r'^ (\w+)_ASAP7_75t_R (\S+) \((.*?)\);',text,re.M|re.S):
        pins={k:v.strip().replace('\\','') for k,v in re.findall(r'\.(\w+)\(([^)]+)\)',body)}
        if 'Y' in pins:
            assert pins['Y'] not in cells
            cells[pins['Y']]=(typ,inst,{k:v for k,v in pins.items() if k!='Y'})
        if typ.startswith('ICG') and inst+'/ENA' in ends:
            gates[inst+'/ENA']=pins['ENA']
        for k,v in pins.items():
            if k not in ('Y','QN','Q','GCLK','L','H'):loads[v].append(inst+'/'+k)
    assert set(gates)==set(ends) and len(set(gates.values()))==2
    @lru_cache(None)
    def paths(net):
        if net=='u_csr.xs[37]':return [[net]]
        if net not in cells:return []
        return [p+[net] for n in cells[net][2].values() for p in paths(n)]
    branches={k:paths(k) for k in sorted(set(gates.values()))}
    assert all(len(v)==1 for v in branches.values())
    branches={k:v[0][1:] for k,v in branches.items()}
    shared=set.intersection(*(set(path) for path in branches.values()))
    assert len(shared)==4 and all(len(path)==9 and shared==set(path[:4]) for path in branches.values())
    spef=folder/'6_final.spef'
    rc=read_spef(spef,set().union(*branches.values()),'npu_flash_end')
    rows=[]
    metadata={}
    for branch,path in branches.items():
        for i,net in enumerate(path,1):
            rec=rc[net]
            typ,inst,_=cells[net]
            assert rec['driver']==inst+'/Y' and rec['loads']==set(loads[net])
            if net in metadata:continue
            metadata[net]=dict(stage=i,cell=typ,driver=rec['driver'],loads=sorted(rec['loads']),wire_fF=rec['wire_fF'],resistors=rec['resistors'])
            rows.append(['공통' if net in shared else branch,i,net,typ,rec['driver'],len(rec['loads']),rec['wire_fF'],rec['resistors']])
    assert len(metadata)==14
    hashes={p.name:measure.sha(p) for p in [folder/'6_final.v',spef]}
    record=dict(scope='Unique standard-cell paths from the link CSR net to the four failing ICG enable pins in the second TT screen. RC is the parent extraction. Wire capacitance excludes Liberty pin loads.',digests=hashes,slack_ps=ends,clock_enables=gates,branches=branches,shared=[x for x in next(iter(branches.values())) if x in shared],nets=metadata)
    (evidence/'clock/enable.json').write_text(json.dumps(record,indent=2)+'\n')
    measure.writecsv(output/'NPU-flash-enable-KO.csv',['분기','단계','신호망','셀 종류','구동 핀','부하 단자 수','배선 용량 (fF)','저항 구간 수'],rows)
    for row in rows:print(*row)
if __name__=='__main__':check(*map(Path,sys.argv[1:]))
