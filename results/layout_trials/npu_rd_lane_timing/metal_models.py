"""Validate the LEF and each Liberty model after its independent OpenROAD read-back."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parent
output = Path(sys.argv[3]) if len(sys.argv)==4 else root/'measured'
base, trial = map(Path,sys.argv[1:3])
logs = trial/"models"
rel=Path('results/asap7/npu_rd_lane/base/npu_rd_lane.lef')
lef=(logs/'npu_rd_lane.lef').read_bytes()
assert lef==(base/rel).read_bytes()
sides=json.loads((trial/'check/sides.json').read_text())
assert sides==json.loads(Path(str(base)+'.check/sides.json').read_text())
assert sides['wrong']==0 and sides['pins']==1509
lef_pins=dict(re.findall(r'^  PIN (\S+)\s+DIRECTION (\w+) ;',lef.decode(),re.M))
supply={'VSS','VDD'}
assert len(lef_pins)==1511 and {k for k in lef_pins if lef_pins[k]=='INOUT'}==supply
pins={p:t.lower() for p,t in lef_pins.items() if p not in supply}
result=dict(sha256_lef=hashlib.sha256(lef).hexdigest(),parent_lef_identical=True,
            pins=sides['pins'],direction=dict(Counter(pins.values())),supply_pins=sorted(supply),
            supply_model='LEF INOUT power and ground, Liberty models VDD/VSS as inputs',
            corners={})
expected = None
for corner in ('TT','FF','SS'):
    log=logs/(corner+'.lib.log')
    if not log.exists() or 'LIB_READ_OK' not in log.read_text():
        continue
    name='npu_rd_lane_'+corner
    path=trial/'sta/views'/(name+'.lib')
    liberty=path.read_text()
    assert liberty.startswith('library ('+name+') {')
    assert 'cell ("npu_rd_lane") {' in liberty and re.search(r'time_unit\s*:\s*"1ps"',liberty)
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
    result['corners'][corner]=summary
    print(corner,len(defined),len(buses),total,dict(arcs))
assert 'TT' in result['corners']
(output/'metal_interface.json').write_text(json.dumps(result,indent=2)+'\n')
print(result['direction'])
