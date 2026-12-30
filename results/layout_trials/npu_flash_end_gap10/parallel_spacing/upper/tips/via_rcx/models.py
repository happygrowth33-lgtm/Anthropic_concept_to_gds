"""Cross-check the loaded Liberty cell, physical ports and timing of the V53 trial."""
from collections import Counter
from pathlib import Path
import csv
import hashlib
import json
import re
import sys

if not __debug__:
    raise ValueError('Enable assertions')
block='npu_flash_end'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def load(path):
    return json.loads(path.read_text())


def physical(lef):
    ports={}
    content=lef.read_text()
    assert re.findall(r'^MACRO (\S+)',content,re.M)==[block]
    for name,dirn,use in re.findall(
            r'^  PIN (\S+)\n    DIRECTION (\w+) ;\n    USE (\w+) ;',content,re.M):
        assert name not in ports
        ports[name]=(dirn.lower(),use)
    assert Counter(ports.values())=={('input','SIGNAL'):2224,('output','SIGNAL'):4369,
                                    ('inout','POWER'):1,('inout','GROUND'):1}
    return ports


def model(path,c,ports,reload):
    arcs=Counter()
    pins={}
    buses=set()
    clocks=[]
    const=[]
    def verify(name,rows):
        body=''.join(rows)
        direction=re.search(r'^      direction : (\w+);$',body,re.M)[1]
        labels=sorted(re.findall(r'^        timing_type : (\w+);$',body,re.M))
        related=re.findall(r'^        related_pin : "([^"]+)";$',body,re.M)
        assert name not in pins
        pins[name]=(direction,labels)
        phy,use=ports[name]
        if use!='SIGNAL':
            assert phy=='inout' and direction=='input' and not labels and name in ('VDD','VSS')
            return
        assert direction==phy
        if name=='clk':
            assert 'clock : true;' in body
            assert labels==['max_clock_tree_path','min_clock_tree_path']
            clocks.append(name)
        elif phy=='input':
            assert labels==['hold_rising','setup_rising'] and related==['clk','clk'],name
        elif labels:
            assert labels==['rising_edge'] and related==['clk'],name
        else:
            assert 'function : "0";' in body and not related,name
            const.append(name)
        arcs.update(labels)
    name=None
    with path.open() as f:
        assert next(f).strip()=='library ('+block+'_'+c+') {'
        cell=[]
        for line in f:
            if line.startswith('  cell '):
                cell.append(line.strip())
            if line.startswith('    bus('):
                buses.add(line.split('"')[1])
            if line.startswith('    pin('):
                assert name is None
                name=line.split('"')[1]
                rows=[]
            elif name is not None:
                if line=='    }\n':
                    verify(name,rows)
                    name=None
                else:
                    rows.append(line)
    assert cell==['cell ("npu_flash_end") {']
    assert name is None and pins.keys()==ports.keys()
    assert clocks==['clk'] and len(buses)==14 and len(const)==137
    assert all(any(n.startswith(b+'[') for n in pins) for b in buses)
    log=reload.read_text()
    assert '[ERROR' not in log and '[WARNING' not in log and 'finished 0 peak' in log
    names=re.findall(r'^LIB_PORT (\S+)',log,re.M)
    assert len(names)==len(set(names)) and set(names)==set(pins)|buses
    assert f'LIBERTY_LOADED {c} {len(names)}' in log
    signature=hashlib.sha256(json.dumps(pins,sort_keys=True).encode()).hexdigest()
    return dict(model_sha256=sha(path),reload_sha256=sha(reload),signals=len(pins)-2,
                power_pins=['VDD','VSS'],buses=len(buses),timing_arcs=arcs,
                arcs_total=sum(arcs.values()),zero_outputs=len(const),signature=signature)


def signoff(stage,corner,pair):
    home=stage/corner
    sources=load(home/'inputs.json')
    log=home/('signoff_'+corner+'.txt')
    raw=log.read_text()
    assert 'FULL_RUN_DONE '+corner+' run' in raw and 'finished 0 peak' in raw
    assert '[ERROR' not in raw and 'stopping only' not in raw
    named=dict(re.findall(r'^VERIFIED_FILE (\S+) (\w{64})$',raw,re.M))
    assert named==sources
    assert pair['inputs'][6]==sources['/work/results/asap7/npu_flash_end/base/6_final.spef']
    assert pair['inputs'][3]==sources['/proj/flow/signoff.tcl']
    for i,name in enumerate(('npu_rd_lane','npu_link_host','ucie_adapter_wrap')):
        assert pair['inputs'][i]==sources[f'/macros/{name}/views/{name}_{corner}.lib']
    metrics={k:float(v) for k,v in re.findall(
        r'^SIGNOFF asap7 npu_flash_end '+corner+r' (\w+) ([-\d.]+)$',raw,re.M)}
    assert metrics['check_ps']==1000 and metrics['macros']==6 and metrics['registers']==3775
    for k,v in pair['metrics'].items():
        if not k.startswith('negative_'):
            assert v==metrics[k],(corner,k,v,metrics.get(k))
    for k in ('setup_pins_rule_ps','strict_setup_reg_ps','strict_hold_reg_ps',
              'strict_fmax_mhz','out_edges_over_100_ps','out_edge_worst_ps'):
        assert k in metrics
    if corner=='TT':
        assert 'WORST power:' not in raw and metrics['power_busy_in_macros_mw']==233.723
    else:
        metrics={k:v for k,v in metrics.items() if not k.startswith('power_')}
    warnings=Counter(re.findall(r'^\[WARNING (\S+)\]',raw,re.M))
    assert 'Warning: There are 16 unconstrained endpoints.' in raw
    return dict(log_sha256=sha(log),metrics=metrics,verified_files=len(sources),
                warnings=warnings,unconstrained_constant_endpoints=16,
                macro_power_complete=('WORST power:' not in raw),
                activity_converged=not bool(warnings['STA-2402']),
                odb=sources['/work/results/asap7/npu_flash_end/base/6_final.odb'])


def run(folder,lef,out,corners):
    timing=load(out/'timing.json')
    ports=physical(lef)
    stats={}
    for c in corners:
        row=signoff(folder,c,timing[c]['after'])
        row['model']=model(folder/'views'/(block+'_'+c+'.lib'),c,ports,folder/c/'reload.log')
        s=row['metrics']
        print(c,row['model']['signals'],row['model']['arcs_total'],'pin rule',s['setup_pins_rule_ps'],
              'strict',s['strict_setup_reg_ps'],s['strict_hold_reg_ps'],s['strict_fmax_mhz'])
        stats[c]=row
    if set(corners)=={'TT','FF','SS'}:
        assert len({v['model']['signature'] for v in stats.values()})==1
        assert len({v['odb'] for v in stats.values()})==1
        result=dict(layout='29dfae2e076c7240',lef_sha256=sha(lef),corners=stats,
                    full_drc=False,ir=False,approved=False)
        (out/'models.json').write_text(json.dumps(result,indent=2)+'\n')
        with (out/'signoff.csv').open('w',newline='') as f:
            w=csv.writer(f,lineterminator='\n')
            fields=list(stats['TT']['metrics'])
            w.writerow(['corner',*fields])
            for k in corners:
                w.writerow([k,*[stats[k]['metrics'].get(key,'') for key in fields]])


if __name__=='__main__':
    run(*map(Path,sys.argv[1:4]),sys.argv[4:] or ['TT','FF','SS'])
