"""Match LEF, all three Liberty views, independent OpenROAD reads and sign-off logs.

Run with the finalization, release, read-back, and CSV export directories.
"""
from collections import Counter
from pathlib import Path
import hashlib,re,sys
from pair_validation import check,sha,get,keep,table,compressed,result,detail,block

finish,release,logs,out=map(Path,sys.argv[1:])
check(finish/'physical/abstract.ok')
lef_path=finish/'physical/npu_hbm_end.lef'
lef=lef_path.read_bytes()
route=get(detail/'final_route.json')
assert sha(lef_path)==route['digest'][lef_path.name]
sides=get(detail/'pin_windows.json')
ports=get(finish/'physical/sides.json')
assert all(sides[k]==ports[k] for k in ['block','width_um','height_um','pins','by_side','power'])
assert sides['wrong']==0 and sides['pins']==10056 and sides['windows']==18
lef_pins=dict(re.findall(r'^  PIN (\S+)\s+DIRECTION (\w+) ;',lef.decode(),re.M))
supply={'VSS','VDD'}
assert len(lef_pins)==10058 and {k for k in lef_pins if lef_pins[k]=='INOUT'}==supply
pins={p:t.lower() for p,t in lef_pins.items() if p not in supply}
models=dict(sha256_lef=hashlib.sha256(lef).hexdigest(),
            pins=sides['pins'],direction=dict(Counter(pins.values())),supply_pins=sorted(supply),
            supply_model='LEF INOUT power and ground, Liberty models VDD/VSS as inputs',
            corners={})
expected = None
for corner in ('TT','FF','SS'):
    log=logs/(corner+'.log')
    if not (logs/(corner+'.ok')).is_file():
        continue
    name='npu_hbm_end_'+corner
    path=release/'views'/(name+'.lib')
    liberty=path.read_text()
    assert liberty.startswith('library ('+name+') {')
    assert 'cell ("npu_hbm_end") {' in liberty and re.search(r'time_unit\s*:\s*"1ps"',liberty)
    defined=dict(re.findall(r'^\s*pin\("([^"]+)"\) \{\s+direction : (\w+);',liberty,re.M))
    assert set(defined)==set(lef_pins)
    assert all(defined[p]==v for p,v in pins.items()) and all(defined[p]=='input' for p in supply)
    buses=set(re.findall(r'^\s*bus\("([^"]+)"\) \{',liberty,re.M))
    assert buses=={p.split('[')[0] for p in pins if '[' in p}
    lines=log.read_text()
    assert 'LIB_READ_OK '+name in lines and '[ERROR' not in lines
    key,model,n=next(line for line in lines.splitlines() if line.startswith('LIB_PINS ')).split()
    names=re.findall(r'^MODEL_PIN (\S+)$',lines,re.M)
    parsed=set(names)
    assert name==model and int(n)==len(names)==len(parsed) and parsed==set(defined)|buses
    related=set(re.findall(r'^\s*related_pin : "([^"]+)";',liberty,re.M))
    assert related<=pins.keys()
    arcs=Counter(re.findall(r'^\s*timing_type : (\w+);',liberty,re.M))
    total=len(re.findall(r'^\s*timing\(\)',liberty,re.M))
    if expected is not None:
        assert expected==(buses,related,arcs,total)
    expected=(buses,related,arcs,total)
    summary=dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                 voltage_V=float(re.search(r'nom_voltage\s*:\s*([\d.]+);',liberty)[1]),
                 temperature_C=float(re.search(r'nom_temperature\s*:\s*([\d.]+);',liberty)[1]),
                 pins=len(defined),bus_groups=len(buses),timing_groups=total,
                 explicit_timing_types=dict(arcs),signal_direction_errors=0,
                 read_all_names=True)
    models['corners'][corner]=summary
    print(corner,len(defined),len(buses),total,dict(arcs))
    for directory in [release,logs]:
        for ext in ['ok','inputs']:check(directory/f'{corner}.{ext}')
    text=(release/('signoff_'+corner+'.txt')).read_text()
    raw=(release/(corner+'.log')).read_text()
    fields=re.findall(r'^SIGNOFF asap7 npu_hbm_end '+corner+r' (\w+) ([-.0-9]+)$',text,re.M)
    assert fields==re.findall(r'^SIGNOFF asap7 npu_hbm_end '+corner+r' (\w+) ([-.0-9]+)$',raw,re.M)
    assert len(fields)==len(dict(fields)) and 'finished 0 peak' in raw and '[ERROR' not in raw
    metrics={k:float(v) for k,v in fields}
    ref=route['corners'][corner]
    assert all(metrics[k]==v for k,v in ref.items() if k not in ['min_negative_internal','max_negative_internal','io_direction_warnings','sha256'])
    assert metrics['check_ps']==1000 and metrics['hold_reg_wns_ps']>=0
    assert metrics['strict_fmax_mhz']>0 and metrics['power_busy_mw']>0 and metrics['power_idle_mw']>0
    assert metrics['strict_hold_reg_ps']<=metrics['hold_reg_wns_ps']
    if corner=='TT':
        assert metrics['setup_reg_ps']>=0 and metrics['setup_pins_rule_ps']>=0
        assert metrics['clock_slew_at_macros_ps']<=100 and not metrics['slew_violations'] and not metrics['cap_violations']
    compressed(log,corner+'.lib.log.gz')
    compressed(release/(corner+'.log'),corner+'.signoff.log.gz')
    summary['signoff']=metrics
    summary['signoff_sha256']=sha(release/('signoff_'+corner+'.txt'))
    summary['checked_against_postroute']=True
    print(corner,metrics['setup_reg_ps'],metrics['hold_reg_wns_ps'],metrics['strict_hold_reg_ps'])
if models['corners']:
    labels=['코너','기준 주기 (ps)','내부 셋업 (ps)','내부 홀드 (ps)','전체 셋업 (ps)','전체 홀드 (ps)','공통 핀 셋업 (ps)',
            '내부 최대 주파수 (MHz)','SRAM 클럭 전이 (ps)','전이 위반','부하 위반','강화 내부 셋업 (ps)','강화 내부 홀드 (ps)',
            '강화 전체 홀드 (ps)','강화 내부 최대 주파수 (MHz)','유휴 전력 (mW)','활동 전력 (mW)']
    keys='check_ps setup_reg_ps hold_reg_wns_ps setup_wns_ps hold_wns_ps setup_pins_rule_ps fmax_mhz clock_slew_at_macros_ps slew_violations cap_violations strict_setup_reg_ps strict_hold_reg_ps strict_hold_wns_ps strict_fmax_mhz power_idle_mw power_busy_mw'.split()
    assert len(labels)==len(keys)+1
    table(out/'NPU-HBM-signoff-KO.csv',labels,[[c]+[v['signoff'][k] for k in keys] for c,v in models['corners'].items()])
    keep('interface.json',models)
    print(models['direction'])
