"""Compare matched GRT timing, checking every addressed data RAM endpoint."""
from pathlib import Path
import csv
import json
import re
import sys

top=Path(__file__).resolve().parent
sys.path[:0]=[str(top.parent/'edge_relief'),str(top.parent/'slew_ss')]
import timing
import branches

TARGET=branches.TARGET
CORNERS=('SS','FF','TT')


def parse_bus(text,c):
    assert 'BUS_INPUT_OK '+c in text and 'BUS_COMPLETE '+c in text
    rows={'min':{},'max':{}}
    for line in text.splitlines():
        if not line.startswith('BUS_PATH '):continue
        _,k,mode,ps,source,pin=line.split()
        assert c==k and pin not in rows[mode]
        rows[mode][pin]=(float(ps),source)
    for mode in rows:
        assert f'BUS_COUNT {c} {mode} 88' in text and len(rows[mode])==88
        for b in range(11):
            for bank in range(2):
                for col in range(4):
                    pin=f'u_wr.bank[{bank}].u_data.m.col[{col}].u_ram/raddr[{b}]'
                    assert rows[mode][pin][1]==f'u_wr.dr_a[{b}]$_DFFE_PP_/QN'
    return rows


def compare(prior,work,c):
    ref=prior/'check'/c
    trial=work/'check'/c
    base=json.loads((prior/'resources.json').read_text())
    test=json.loads((work/'resources.json').read_text())
    assert test['prior_odb_sha256']==base['trial_odb_sha256']
    a,x,left,w1,sha1=timing.read(c,ref,True,base)
    b,y,right,w2,sha2=timing.read(c,trial,True,test)
    assert (trial/'check.tcl').read_bytes()==(ref/'check.tcl').read_bytes()+b'\n'+(top/'bus.tcl').read_bytes()
    assert a.pop('check.tcl')!=b.pop('check.tcl') and a==b
    assert w1==w2
    for key in ('tree_min_ps','tree_max_ps','clock_slew_at_macros_ps'):
        assert x[key]==y[key]
    addr=branches.parse(prior/'address'/c/'probe.log',c)
    data=parse_bus((trial/'probe.log').read_text(),c)
    detail=[]
    for bit in range(11):
        for bank in range(2):
            for col in range(4):
                pin=f'u_wr.bank[{bank}].u_data.m.col[{col}].u_ram/raddr[{bit}]'
                row=dict(corner=c,bit=bit,bank=bank,column=col,pin=pin)
                for mode,name in [('max','setup'),('min','hold')]:
                    value,src=data[mode][pin]
                    prev=None
                    if bit==1:
                        prev,source=addr['hold40244',mode][pin]
                        assert source==src
                    row['before_'+name]=prev
                    row['after_'+name]=value
                detail.append(row)
    selected=[v for v in detail if v['bit']==1]
    result=dict(baseline=x,modified=y,baseline_sha256=sha1,trial_sha256=sha2,
                matched_warnings=len(w1),other_inputs_match=True,new_slew_pins=sorted(set(right)-set(left)),
                setup_endpoints=sum(v['after_setup']<0 for v in detail),
                hold_endpoints=sum(v['after_hold']<0 for v in detail),
                before_bit1_failures=sum(v['before_setup']<0 for v in selected),
                after_bit1_failures=sum(v['after_setup']<0 for v in selected),
                worst_setup_pin=min(data['max'],key=lambda k:data['max'][k][0]),
                worst_hold_pin=min(data['min'],key=lambda k:data['min'][k][0]),
                bus_setup_ps=min(v['after_setup'] for v in detail),bus_hold_ps=min(v['after_hold'] for v in detail),
                before_target=addr['hold40244','max'][TARGET][0],target=data['max'][TARGET][0],
                before_bit1_hold_ps=min(v['before_hold'] for v in selected),
                after_bit1_hold_ps=min(v['after_hold'] for v in selected))
    print(c,'setup WNS',x['common_setup_ps'],y['common_setup_ps'],'TNS',x['common_setup_tns'],y['common_setup_tns'],
          'hold',y['hold_ps'],'slew',y['slew_violations'],'bus',result['bus_setup_ps'],result['bus_hold_ps'],
          'target',result['target'],'fail',result['setup_endpoints'],result['hold_endpoints'])
    return result,detail


def write_report(prior,work):
    table={}
    rows=[]
    for c in CORNERS:
        if not (work/'check'/c/'validated.sha').is_file():continue
        table[c],items=compare(prior,work,c)
        rows.extend(items)
    assert table
    (work/'timing.json').write_text(json.dumps(table,indent=2)+'\n')
    with (work/'endpoints.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    write_report(*map(Path,sys.argv[1:]))
