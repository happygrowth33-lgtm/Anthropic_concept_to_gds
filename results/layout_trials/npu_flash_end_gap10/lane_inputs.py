"""Quantify boundary pin differences from the original and R2 Liberty files."""
import csv
import hashlib
import json
from pathlib import Path
import re
import sys


def pins(view):
    text=view.read_text()
    assert re.search(r'time_unit\s*:\s*"1ps"',text) and 'capacitive_load_unit (1,fF)' in text
    result={}
    for pin,body in re.findall(r'^    pin\("(r_valid|r_data\[\d+\])"\) \{\n(.*?)^    \}',text,re.M|re.S):
        assert pin not in result and 'direction : input' in body
        values={'cap_ff':float(re.search(r'capacitance\s*:\s*([\d.]+)',body)[1])}
        for t,block in re.findall(r'timing_type\s*:\s*(setup|hold)_rising;(.*?)^      \}',body,re.M|re.S):
            for sense,x in re.findall(r'(rise|fall)_constraint\(scalar\) \{\s*values\("([-\d.]+)"\)',block):
                values[f'{t}_{sense}_ps']=float(x)
        assert len(values)==5
        result[pin]=values
    assert set(result)=={'r_valid',*(f'r_data[{i}]' for i in range(512))}
    return result


def compare(a,b):
    entries=[]
    summary={}
    for c in ['TT','FF','SS']:
        old,new=[folder/f'npu_rd_lane_{c}.lib' for folder in [a,b]]
        before,after=pins(old),pins(new)
        metrics={}
        for signal in sorted(before):
            record=dict(corner=c,pin=signal)
            for k,x in before[signal].items():
                y=after[signal][k]
                delta=round(y-x,6)
                record[k+'_before']=x
                record[k+'_r2']=y
                record[k+'_delta']=delta
                if signal.startswith('r_data'):
                    metrics.setdefault(k,[]).append((delta,signal))
            entries.append(record)
        summary[c]=dict(source=[hashlib.sha256(f.read_bytes()).hexdigest() for f in [old,new]],
                        valid=entries[-1],data={key:dict(minimum=min(v),maximum=max(v)) for key,v in metrics.items()})
        assert entries[-1]['pin']=='r_valid'
        print(c,entries[-1]['setup_fall_ps_delta'],entries[-1]['hold_fall_ps_delta'],metrics['setup_fall_ps'] and max(metrics['setup_fall_ps']))
    dest=Path(__file__).resolve().parent
    with (dest/'lane_inputs.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(entries[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(entries)
    (dest/'lane_inputs.json').write_text(json.dumps(summary,indent=2)+'\n')


if __name__=='__main__':
    compare(*map(Path,sys.argv[1:]))
