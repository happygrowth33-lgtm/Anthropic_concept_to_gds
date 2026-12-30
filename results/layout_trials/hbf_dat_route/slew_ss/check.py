"""Check every changed guide, grid resource and saved route against the v4 exports."""
import sys
from pathlib import Path
from plan import audit,route,json


def check(cache,work):
    folder=work/'physical'
    old,trial=[route.read_rows(folder/name) for name in ['original.tsv','trial.tsv']]
    prev,chosen=[route.read_rows(cache/'physical'/name) for name in ['original.tsv','trial.tsv']]
    new=route.read_rows(work/'original/original.tsv')
    assert len(old)==len(trial)==73 and set(old)==set(trial)
    assert old=={**prev,**new} and len(new)==4
    assert len(chosen)==69 and all(trial[k]==chosen[k] for k in chosen)
    info,rows=audit.summarize(old,trial,cache/'original')
    data=json.loads((work/'plan.json').read_text())
    assert all(data[k]==v for k,v in info.items())
    assert data['extra']==[row for row in rows if row[0] in new]
    assert data['new_guide_plan_sha256']==route.digest(folder/'trial.tsv')
    assert info['before']['terminal_access']==info['after']['terminal_access']==156
    assert info['total']['increased_excess']==0
    info['saved']=audit.check_saved(folder,old,trial)
    prior=json.loads((cache/'resources.json').read_text())
    for key in ('original_guide_sha256','verilog_sha256'):
        assert info['saved'][key]==prior['saved'][key]
    for key in ('before','after'):
        assert 'HBF_GUIDES '+('0' if key=='before' else '1')+' 73 156 6593 1581' in (folder/('before.log' if key=='before' else 'run.log')).read_text()
    info.update(baseline_odb_sha256=prior['baseline_odb_sha256'],trial_odb_sha256=(work/'trial.sha').read_text().split()[0],
                grid_sha256=prior['grid_sha256'],extra_nets=sorted(new),records_before=sum(map(len,old.values())),
                records_after=sum(map(len,trial.values())),scope='Reopened guided database. No detailed routing or extraction.')
    (work/'resources.json').write_text(json.dumps(info,indent=2)+'\n')
    print(info['saved']['changed_nets'],info['saved']['unchanged_nets'],info['total'])


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    check(*map(Path,sys.argv[1:]))
