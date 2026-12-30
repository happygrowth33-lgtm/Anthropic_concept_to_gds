"""Confirm V1 cuts on M1 and on named M2, including unchanged stacked V2 landing areas."""
from pathlib import Path
import json,sys,hashlib
from collections import Counter
if not __debug__:raise ValueError()
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[4]/'via_array'))
from verify import covered,rectangle
def check(folder,lef,tech):
    # Local (279,45) moves to (270,45). VIA12 includes its own M1 landing.
    # Only the half formerly extending past the right side of AND3/Y disappears.
    lib=lef.read_text().split('MACRO AND3x1_ASAP7_75t_R\n',1)[1].split('END AND3x1_ASAP7_75t_R',1)[0]
    pin=lib.split('PIN Y\n',1)[1].split('END Y',1)[0]
    assert 'SIZE 0.324 BY 0.27 ;' in lib and 'DIRECTION OUTPUT' in pin
    assert 'LAYER M1 ;' in pin and 'RECT 0.261 0.034 0.279 0.094 ;' in pin
    via=' '.join(tech.read_text().split('VIA VIA12 Default',1)[1].split('END VIA12',1)[0].split())
    assert via==('LAYER M1 ; RECT -0.009 -0.011 0.009 0.011 ; '
                 'LAYER M2 ; RECT -0.014 -0.009 0.014 0.009 ; '
                 'LAYER V1 ; RECT -0.009 -0.009 0.009 0.009 ;')
    read=lambda n:json.loads((folder/(n+'.json')).read_text())
    raw=read('sites');before=read('base.shapes');after=read('probe.shapes')
    comp=read('comparison')
    assert before['sha256']==comp['before'] and after['sha256']==comp['after']
    assert before['samples'].keys()==after['samples'].keys()==raw.keys() and len(raw)==27
    for name,site in raw.items():
        x,y=site['center_nm']
        z=x-9;u=site['opposite_nm']
        prior,trial=before['samples'][name],after['samples'][name]
        a=rectangle(x-9,y-9,x+9,y+9)
        b=rectangle(z-9,y-9,z+9,y+9)
        assert a in prior['V1'] and b not in prior['V1'] and b in trial['V1'] and a not in trial['V1']
        # Match exact M1 rectangles including multiplicity, in the complete 210 nm sample.
        old_m1=Counter(map(tuple,prior['M1']))
        new_m1=Counter(map(tuple,trial['M1']))
        outside=tuple(rectangle(x,y-11,x+9,y+11))
        assert old_m1==new_m1+Counter([outside]),name
        assert covered(rectangle(z-9,y-11,z+9,y+11),trial['M1'])
        assert covered(rectangle(z-14,y-9,z+14,y+9),trial['M2'])
        assert Counter(map(tuple,prior['V1']))+Counter([tuple(b)])==Counter(map(tuple,trial['V1']))+Counter([tuple(a)])
        assert all(covered(b,trial[k]) for k in ['M1','M2','named']),name
        assert covered(rectangle(min(z,u)-9,y-9,max(z,u)+9,y+9),trial['M2']),name
        assert prior['V2']==trial['V2']
        if site['stacked']:assert a in trial['V2'] and covered(a,trial['M2'])
    result={k:v for k,v in comp.items() if k!='rows'}
    result.update(contacts_checked=len(raw),stacked=sum(s['stacked'] for s in raw.values()),M1_M2_full_coverage=True,named_metal=True,shift_nm=-9,
        removed_M1_nm2_per_contact=9*22,added_M1_nm2_per_contact=0,
        v1_on_pin_nm2_before=9*18,v1_on_pin_nm2_after=18*18,
        lef_sha256=hashlib.sha256(lef.read_bytes()).hexdigest(),tech_sha256=hashlib.sha256(tech.read_bytes()).hexdigest())
    (folder/'result.json').write_text(json.dumps(result,indent=1)+'\n')
    print('Geometry verified',result['contacts_checked'],result['stacked'],result['resolved'],result['remaining'],result['added'])
if __name__=='__main__':check(*map(Path,sys.argv[1:]))
