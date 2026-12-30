"""Select the band-zero branch that clocks the remaining lane-one capture flops."""
import gzip,json,re,sys
from pathlib import Path
here=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(here))
import measure

def scan(netlist,old,new):
    p=here/'measured/clock'
    assert measure.sha(netlist)==json.loads((p/'pair_nets.json').read_text())['digests']['6_final.v']
    data=netlist.read_text()
    clock={}
    driver={}
    for typ,inst,body in re.findall(r'^ (\w+)_ASAP7_75t_R (\S+) +\((.*?)\);',data,re.M|re.S):
        pins={k:v.strip().replace('\\','') for k,v in re.findall(r'\.(\w+)\(([^)]+)\)',body)}
        inst=inst.lstrip('\\')
        if 'CLK' in pins:clock[inst]=pins['CLK']
        if typ.startswith(('INV','BUF','HB')) and 'Y' in pins and 'A' in pins:driver[pins['Y']]=(inst,pins['A'])
        if typ.startswith('ICG'):driver[pins['GCLK']]=(inst,pins['CLK'])
    a=json.loads((p/'matched.json').read_text())['corners']['TT']
    log=gzip.decompress((p/'matched_TT.log.gz').read_bytes())
    import hashlib
    assert hashlib.sha256(log).hexdigest()==a['log_sha256']
    paths=[]
    for slack,src,end in re.findall(r'^NEG min ([-.0-9]+) (\S+) (\S+)$',log.decode(),re.M):
        if src.startswith('u_adapter/'):continue
        assert src.startswith('u_rd.lane[1].u_lane/') and end.endswith('/D')
        n=clock[end[:-2]]
        chain=[]
        while n!='clk':
            inst,n=driver[n]
            assert inst not in chain
            chain.append(inst)
        assert 'cp_d_band0_42' in chain
        paths.append(dict(start=src,end=end,slack_ps=float(slack),cells=chain))
    assert len(paths)==24
    band=next(x for x in json.loads((p/'sites.json').read_text()) if x['name']=='cp_d_band0_42')
    assert band['screenable'] and band['cell'].startswith('HB4xp67_') and band['replacement'].startswith('BUFx4_')
    rows=old.read_text().splitlines()
    assert len(rows)==30
    rows.append(' '.join(str(band[k]) for k in ('name','cell','replacement','x','y')))
    assert len({r.split()[0] for r in rows})==31
    text='\n'.join(rows)+'\n'
    if new.exists():assert new.read_text()==text
    else:new.write_text(text)
    (p/'capture.json').write_text(json.dumps(dict(branch=band['name'],paths=paths),indent=2)+'\n')
    print('CLOCK_FANIN',len(paths),'on',band['name'])
if __name__=='__main__':scan(*map(Path,sys.argv[1:]))
