"""Record project timing at 1 GHz. Keep local I/O margins separate from the shared budget."""
from pathlib import Path
import json
import re
import sys


def fields(folder, corner):
    p = folder / ('signoff_'+corner+'.txt')
    if not p.exists():
        return {}
    selected = {}
    for name, value in re.findall(
            rf'^SIGNOFF asap7 weight_stage_ctl {corner} (\w+) ([-+0-9.]+)\n',
            p.read_text(errors='replace'), re.M):
        if name in selected:
            assert selected[name] == float(value)
        selected[name] = float(value)
    if selected:
        assert selected['check_ps'] == 1000
    return selected


base, trial = map(Path, sys.argv[1:3])
assert trial.name == base.name + '_slew1'
keys = ('check_ps', 'registers', 'setup_wns_ps','setup_reg_ps','setup_out_ps','setup_in_ps',
        'setup_pins_rule_ps','hold_reg_wns_ps','slew_violations','cap_violations',
        'fanout_violations', 'fmax_mhz', 'fmax_pins_mhz', 'strict_setup_reg_ps',
        'strict_hold_reg_ps','out_edges_over_100_ps','out_edge_worst_ps')
measured = {}
for corner in ('TT','SS','FF'):
    original, new = fields(base,corner), fields(trial,corner)
    if not new or 'registers' not in new:
        continue
    assert original['registers'] == new['registers'] == 14297
    row = {key:dict(before=original[key], after=new[key]) for key in keys if key in new}
    if corner == 'TT' and 'setup_pins_rule_ps' in new:
        row['setup_at_project_budget_ps'] = {
            role:min(row['setup_reg_ps'][role],row['setup_pins_rule_ps'][role])
            for role in ('before','after')}
    measured[corner] = row
assert 'TT' in measured
report = dict(source=trial.name, stage=(trial/'state').read_text().split()[0],
              scope='Emitted project timing fields only. Missing corners and fields are pending. No GDS, power or functional approval.',
              measured=measured)
out = Path(__file__).with_name('measured')/'project_timing.json'
out.write_text(json.dumps(report,indent=2)+'\n')
for corner,row in measured.items():
    print(corner, {k: v['after'] for k,v in row.items() if k in ('setup_reg_ps','setup_pins_rule_ps','setup_out_ps','hold_reg_wns_ps','slew_violations')})
