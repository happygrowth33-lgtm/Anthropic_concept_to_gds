"""Report the result of the 33-site local trial, even if any rules regress."""
from pathlib import Path
from collections import Counter
import hashlib,json,sys
if not __debug__:raise RuntimeError()
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[4]/'via_array'))
from verify import covered,rectangle
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(w,lef,tech):
    lib=lef.read_text()
    for cell in ['AOI21x1','OAI21x1']:
        n=cell+'_ASAP7_75t_R'
        part=lib.split('MACRO '+n+'\n',1)[1].split('END '+n,1)[0]
        pin=part.split('PIN Y\n',1)[1].split('END Y',1)[0]
        assert 'SIZE 0.432 BY 0.27 ;' in part and 'DIRECTION OUTPUT' in pin and 'LAYER M1 ;' in pin
        for x,u in [('0.018','0.036'),('0.396','0.414')]:
            assert f'RECT {x} 0.027 {u} 0.243 ;' in pin
    via=' '.join(tech.read_text().split('VIA VIA12 Default',1)[1].split('END VIA12',1)[0].split())
    assert via==('LAYER M1 ; RECT -0.009 -0.011 0.009 0.011 ; '
                 'LAYER M2 ; RECT -0.014 -0.009 0.014 0.009 ; '
                 'LAYER V1 ; RECT -0.009 -0.009 0.009 0.009 ;')
    sites,b,a,comp=[json.loads((w/(name+'.json')).read_text()) for name in ('sites','base.shapes','probe.shapes','comparison')]
    assert b['sha256']==comp['before']==sha(w/'base.gds') and a['sha256']==comp['after']==sha(w/'probe.gds')
    assert set(sites)==set(b['samples'])==set(a['samples']) and len(sites)==33
    assert comp['windows']==126 and comp['rules']==265 and comp['target']=={'M1.S.6':33}
    removed_area=0
    for net,site in sites.items():
        x,y=site['center_nm'];dx=site['dx_nm'];z=x+dx;u=site['opposite_nm']
        lx,ly=site['local_nm']
        assert lx+dx in (27,405) and 27<=ly-11<ly+11<=243
        old=b['samples'][net];new=a['samples'][net]
        c=rectangle(x-9,y-9,x+9,y+9);d=rectangle(z-9,y-9,z+9,y+9)
        assert c in old['V1'] and d not in old['V1'] and d in new['V1'] and c not in new['V1']
        assert Counter(map(tuple,old['V1']))+Counter([tuple(d)])==Counter(map(tuple,new['V1']))+Counter([tuple(c)])
        assert old['V2']==new['V2']
        assert covered(rectangle(z-9,y-11,z+9,y+11),old['M1']) and covered(rectangle(z-9,y-11,z+9,y+11),new['M1'])
        assert all(covered(d,new[k]) for k in ('M1','M2','named'))
        assert covered(rectangle(z-14,y-9,z+14,y+9),new['M2'])
        assert covered(rectangle(min(z,u)-9,y-9,max(z,u)+9,y+9),new['M2'])
        if site['stacked']:assert c in new['V2'] and covered(c,new['M2'])
        # The deck can merge the two adjacent horizontal rectangles on M1.
        # Prove equality of the unions on the original DBU grid, regardless of partition.
        own,trial=old['M1'],new['M1']
        sign=(1 if ly==45 else -1)*(1 if site['orient']=='N' else -1)
        miss=rectangle(x-9,min(y,y+sign*11),x+9,max(y,y+sign*11))
        assert all(covered(rect,own) for rect in trial+[miss]),net
        assert all(covered(rect,trial+[miss]) for rect in own),net
        l0,b0,r0,t0=miss
        assert all(l>=r0 or r<=l0 or bot>=t0 or t<=b0 for l,bot,r,t in trial),net
        removed_area+=(r0-l0)*(t0-b0)
    def counts(state):
        return Counter((k,who,*box) for row in comp['rows'] for k,who,box,_ in row[state])
    prior=counts('previous');trial=counts('trial')
    def by_rule(data):return Counter(k for k,who,*coords in data.elements() if who=='wires')
    assert by_rule(prior)=={'M1.S.2':7,'M1.S.6':33,'V1.S.4':13}
    assert removed_area==16*33*18*11
    targeted=Counter(('M1.S.6','wires',*r['marker']) for r in sites.values())
    secondary=Counter((k,who,*box) for row in comp['rows'] for k,who,box,_ in row['previous']
                      if row['window'] in (4,15,22) and k=='V1.S.4')
    assert sorted(sites[n]['window'] for n in ('_04649_','_04430_','_04823_'))==[4,15,22]
    assert secondary.total()==3 and prior-trial==targeted+secondary
    assert not trial-prior and by_rule(trial)=={'M1.S.2':7,'V1.S.4':10}
    result=dict(contacts_checked=len(sites),stacked=sum(s['stacked'] for s in sites.values()),
                lef_sha256=sha(lef),tech_sha256=sha(tech),M1_M2_full_coverage=True,named_M2=True,
                V1_on_pin_nm2=324,removed_M1_area_nm2=removed_area//16,
                wire_before=by_rule(prior),wire_after=by_rule(trial),
                all_added=(trial-prior).total(),all_removed=(prior-trial).total(),
                **{k:v for k,v in comp.items() if k!='rows'})
    result['eligible_for_full_trial']=not (trial-prior) and not comp['remaining'] and (prior-trial).total()==36
    (w/'result.json').write_text(json.dumps(result,indent=1)+'\n')
    print('Outputs',len(sites),'remaining',by_rule(trial),'removed',comp['removed'],'new',comp['added'])
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
