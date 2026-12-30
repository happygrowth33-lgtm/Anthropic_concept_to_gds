"""Choose the 73-net detailed-routing candidate based on three verified corners."""
from pathlib import Path
import json
import sys

def select(trial,previous):
    get=lambda p:json.loads(p.read_bytes())
    a,b=get(trial/'timing.json'),get(previous/'timing.json')
    assert set(a)==set(b)=={'TT','SS','FF'}
    for k in a:
        current,old=a[k]['modified'],b[k]['modified']
        assert a[k]['baseline']==b[k]['baseline']
        assert a[k]['input_hashes_equal_except_guide_db'] and not a[k]['new']
        assert not a[k]['remaining'] and current['slew_margin_ps']>=0
        assert all(current[stat]==0 for stat in ('slew_violations','fanout_violations','cap_violations'))
        assert current['common_setup_ps']>=old['common_setup_ps']-.001
        assert current['hold_ps']>=max(0,old['hold_ps']-.001)
        assert current['common_setup_tns']>=old['common_setup_tns']-.001
        assert current['clock_slew_at_macros_ps']<=100
    assert a['TT']['modified']['common_setup_ps']>=0
    assert a['SS']['modified']['slew_violations']==0<b['SS']['modified']['slew_violations']
    c,d=get(trial/'resources.json'),get(previous/'resources.json')
    assert c['saved']['changed_nets']==73 and c['after']['terminal_access']==156
    assert c['total']['increased_excess']==0
    assert all(c['total'][v]<=d['total'][v] for v in ('excess_after','overfull_after'))
    print('CANDIDATE_ONLY 73 signals, clean slew, SS setup still requires closure')


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    select(*map(Path,sys.argv[1:]))
