"""Compare separately measured project-corner logs for the reference, timing1 and M7."""
from pathlib import Path
import json
import csv
import sys
from metal_audit import timing,sha

out=Path(__file__).resolve().parent/'measured'


def main(reference,repair,metal):
    trial=json.loads((out/'metal.json').read_text())
    base=Path('results/asap7/npu_rd_lane/base')
    assert sha(repair/base/'6_final.def')==trial['original_def']
    assert sha(metal/'6_final.def')==trial['trial_def']
    assert sha(repair/base/'6_final.v')==sha(metal/'sta'/base/'6_final.v')
    assert sha(repair/'src/flow/signoff.tcl')==sha(reference/'src/flow/signoff.tcl')
    keys=('check_ps','setup_reg_ps','hold_reg_wns_ps','setup_in_ps','setup_out_ps','setup_pins_rule_ps',
          'slew_violations','cap_violations','fanout_violations','strict_setup_reg_ps','strict_hold_reg_ps')
    rows=[]
    for c in ('TT','FF','SS'):
        middle=repair/('signoff_'+c+'.txt')
        if not middle.exists() or 'power_idle_mw' not in middle.read_text():continue
        for stage,workspace in [('reference',reference),('timing1',repair),('M7',metal/'sta')]:
            log=workspace/('signoff_'+c+'.txt')
            values=timing(log.read_text(),c)
            assert values['check_ps']==1000 and 'power_idle_mw' in values
            rows.append(dict(corner=c,stage=stage,**{k:values[k] for k in keys},
                             clock_midpoint_ps=round((values['tree_min_ps']+values['tree_max_ps'])/2,1),
                             log_sha256=sha(log)))
            if stage=='timing1':(out/f'timing1_{c}.log').write_bytes(log.read_bytes())
    assert rows and [r['stage'] for r in rows[:3]]==['reference','timing1','M7']
    assert [r['setup_reg_ps'] for r in rows[:3]]==[-29.1,-19.0,2.2]
    with (out/'metal_sequence.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print('Measured stages:',[(r['corner'],r['stage'],r['setup_reg_ps'],r['hold_reg_wns_ps']) for r in rows])


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
