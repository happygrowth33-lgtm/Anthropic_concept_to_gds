"""Joint, like-for-like V53/I126 signoff and SS slew comparison at printed precision."""
from collections import Counter
from pathlib import Path
import csv
import json
import re
import sys
if not __debug__:raise RuntimeError('Enable checks')
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[1]))
from models import load,physical,model,sha


def warnings(log):
    return Counter(re.findall(r'^\[WARNING (\S+)\]',log,re.M))


def metrics(log,c):
    rows=re.findall(r'^SIGNOFF asap7 npu_flash_end '+c+r' (\w+) ([-\d.]+)$',log,re.M)
    assert len(rows)==len(dict(rows))
    table={k:float(v) for k,v in rows}
    assert table['check_ps']==1000 and table['macros']==6 and table['registers']==3775
    for field in ['setup_reg_ps','hold_reg_wns_ps','setup_in_ps','setup_out_ps','setup_pins_rule_ps',
                  'strict_setup_reg_ps','strict_hold_reg_ps','out_edges_over_100_ps',
                  'clock_slew_at_macros_ps','slew_violations','cap_violations']:
        assert field in table
    if c!='TT':
        table={k:v for k,v in table.items() if not k.startswith('power_')}
    else:
        assert 'WORST power:' not in log and table['power_busy_in_macros_mw']==233.723
    return table


def read_case(root,c):
    home=root/c
    log=home/('signoff_'+c+'.txt')
    text=log.read_text()
    assert f'FULL_RUN_DONE {c} run' in text and 'finished 0 peak' in text
    assert '[ERROR' not in text and 'stopping only this' not in text
    manifest=load(home/'inputs.json')
    observed=dict(re.findall(r'^VERIFIED_FILE (\S+) (\w{64})$',text,re.M))
    assert observed==manifest
    assert 'Warning: There are 16 unconstrained endpoints.' in text
    result=dict(metrics=metrics(text,c),warnings=warnings(text),log_sha256=sha(log),verified_files=len(manifest),
                macro_power_complete='WORST power:' not in text,
                activity_converged=not bool(warnings(text)['STA-2402']))
    return result,manifest,text


def slow(log,m):
    rows=re.findall(r'^OVER slew (\S+)\s+([.\d]+)\s+([.\d]+)',log,re.M)
    pins={pin:(float(lim),float(value)) for pin,lim,value in rows}
    assert len(rows)==len(pins)==m['slew_violations']
    return pins


def compare_slew(src,dst,folder):
    with (here/'measured/sites.csv').open() as f:sites=list(csv.DictReader(f))
    target={row['instance']+'/Y':row for row in sites}
    assert len(target)==126 and set(target)<=src.keys()
    for pin,row in target.items():assert src[pin][1]==float(row['ss_before_ps'])
    records=[]
    for pin in sorted(src.keys()|dst.keys()):
        first=src.get(pin)
        second=dst.get(pin)
        label='added' if not first else ('cleared' if not second else 'remained')
        if first and second and first==second and pin not in target:continue
        limit=(first or second)[0]
        if first and second:assert first[0]==second[0]
        records.append([pin,label,int(pin in target),target.get(pin,{}).get('net',''),limit,
            first[1] if first else '',second[1] if second else '',
            round(second[1]-first[1],1) if first and second else ''])
    with (folder/'slew_delta.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('pin status replaced_driver net limit_ps before_if_over_ps after_if_over_ps change_if_both_ps'.split())
        w.writerows(records)
    updated={p[:-1]+'A' for p in target}
    new=dst.keys()-src.keys()
    return dict(before=len(src),after=len(dst),cleared=len(src.keys()-dst.keys()),added=len(new),
                target_total=len(target),target_cleared=len(target.keys()-dst.keys()),
                target_remaining=len(target.keys()&dst.keys()),added_at_inputs=len(new&updated),
                changed_persisting=sum(src[k]!=dst[k] for k in src.keys()&dst.keys()),
                changed_added=sorted(new))


def compare(reference,trial,lef,out,corners):
    out.mkdir(exist_ok=True,parents=True)
    db=trial.parent/'full'
    base=load(here.parents[1]/'measured/models.json')
    layout=load(here/'measured/connect.json')['layout']
    assert layout=='00aa9fada5fa2697' and base['layout']=='29dfae2e076c7240'
    assert base['lef_sha256']==sha(lef)
    odb=sha(db/'6_final.odb')
    spef=sha(db/'6_final.spef')
    rc=load(here/'measured/rc.json')
    assert rc['spef_sha256'][1]==spef
    ports=physical(lef)
    allstats={}
    for c in corners:
        assert c in ('SS','TT','FF')
        a,inputs,log=read_case(reference,c)
        b,outputs,latest=read_case(trial,c)
        assert base['corners'][c]['log_sha256']==a['log_sha256']
        assert inputs.keys()==outputs.keys()
        change={Path(k).name:outputs[k] for k in inputs if inputs[k]!=outputs[k]}
        assert change=={'6_final.odb':odb,'6_final.spef':spef}
        assert a['warnings']==b['warnings']
        x,y=a['metrics'],b['metrics']
        now=dict(before=a,after=b,scope='OpenROAD signoff as printed, ps',layout=layout,odb=odb,spef=spef)
        if c=='SS':
            now['slew']=compare_slew(slow(log,x),slow(latest,y),out)
            print('SS SLEW',json.dumps({k:v for k,v in now['slew'].items() if k!='changed_added'}))
        if (trial/c/'reload.log').exists():
            view=trial/'views'/('npu_flash_end_'+c+'.lib')
            info=model(view,c,ports,trial/c/'reload.log')
            old=base['corners'][c]['model']
            for key in ['signature','signals','arcs_total','timing_arcs','zero_outputs','buses']:
                assert info[key]==old[key],key
            now['model']=info
        print(c,y['setup_reg_ps'],y['hold_reg_wns_ps'],y['setup_pins_rule_ps'],y['slew_violations'],y['cap_violations'])
        (out/(c+'.json')).write_text(json.dumps(now,indent=2)+'\n')
        allstats[c]=now
    if set(corners)=={'TT','SS','FF'}:
        with (out/'signoff.csv').open('w',newline='') as f:
            w=csv.writer(f,lineterminator='\n')
            w.writerow(['corner','metric','V53','I126','delta'])
            for c in ['TT','SS','FF']:
                old,new=(allstats[c][k]['metrics'] for k in ('before','after'))
                for key in sorted(old.keys()|new.keys()):
                    change=round(new[key]-old[key],6) if key in old and key in new else ''
                    w.writerow([c,key,old.get(key,''),new.get(key,''),change])


if __name__=='__main__':
    compare(*map(Path,sys.argv[1:5]),sys.argv[5:] or ['TT','SS','FF'])
