"""Check the two standard finish reports with the same 900 ps routing SDC."""
import hashlib
import json
import re
from pathlib import Path
import sys

dest=Path(__file__).resolve().parent/'measured'
rel=Path('reports/asap7/weight_stage_ctl/base/6_finish.rpt')
sdc=Path('results/asap7/weight_stage_ctl/base/6_final.sdc')


def report(job):
    text=(job/rel).read_text()
    record = {}
    for label in ('max slew','max fanout','max cap','setup','hold'):
        n,=re.findall('^'+label+r' violation count (\d+)$',text,re.M)
        record[label.replace(' ','_')+'_violations']=int(n)
    for label in ('tns max','wns max'):
        value,=re.findall('^'+label+r' (-?[\d.]+)$',text,re.M)
        record[label[:3]+'_ps']=float(value)
    record['over_slew_320_ps']=sorted(set(re.findall(r'^(\S+)\s+320\.00\s+[0-9.]+\s+-\d+\.\d+\s+\(VIOLATED\)',text,re.M)))
    assert len(record['over_slew_320_ps'])==record['max_slew_violations']
    return record


def compare(old,new):
    constraints=(old/sdc).read_bytes()
    assert constraints==(new/sdc).read_bytes()
    assert b'create_clock -name clk -period 900.0000 [get_ports {clk}]' in constraints
    a=report(old)
    b=report(new)
    original=set(re.findall(r'^OVER slew (\S+) ',(old/'signoff_TT.txt').read_text(),re.M))
    assert set(a['over_slew_320_ps'])==original and len(original)==49
    assert b['max_slew_violations']==b['max_cap_violations']==b['max_fanout_violations']==b['hold_violations']==0
    result=dict(phase='ORFS 6_finish, 900 ps routing constraints, separate from the 1000 ps project check',
                sdc_sha256=hashlib.sha256(constraints).hexdigest(), original=a, ten_buffers=b,
                wns_change_ps=round(b['wns_ps']-a['wns_ps'],2), tns_change_ps=round(b['tns_ps']-a['tns_ps'],2),
                setup_count_change=b['setup_violations']-a['setup_violations'])
    (dest/'finish900.json').write_text(json.dumps(result,indent=2)+'\n')
    print('Slew',a['max_slew_violations'],b['max_slew_violations'],'WNS',a['wns_ps'],b['wns_ps'],
          'setup count',a['setup_violations'],b['setup_violations'])


if __name__=='__main__':
    compare(*map(Path,sys.argv[1:]))
