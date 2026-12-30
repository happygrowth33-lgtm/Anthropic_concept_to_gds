"""Reconcile exact marker locations and inspect both sides of every moved VIA12."""
from pathlib import Path
import hashlib,json,sys,re
from collections import Counter
if not __debug__:raise ValueError()
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[4]/'via_array'))
from verify import covered,rectangle
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def pin_overlap(layers,x,y):
    # 1 nm LEF coordinates and integral 18 nm contact edges.
    return sum(any(l<=a<r and b<=t<u for l,b,r,u in layers)
               for a in range(x-9,x+9) for t in range(y-9,y+9))
def run(d,lef,tech):
    files=lambda name:json.loads((d/(name+'.json')).read_text())
    lib=lef.read_text();text=tech.read_text()
    assert 'LAYER V1 ; RECT -0.009 -0.009 0.009 0.009 ;' in ' '.join(text.split('VIA VIA12 Default')[1].split('END VIA12')[0].split())
    raw,comp,before,after=map(files,['sites','comparison','base.shapes','probe.shapes'])
    assert len(raw)==16 and set(raw)==set(before['samples'])==set(after['samples'])
    assert comp['before']==before['sha256']==sha(d/'base.gds') and comp['after']==after['sha256']==sha(d/'probe.gds')
    assert comp['windows']==126 and comp['rules']==265 and comp['halo_nm']==2000
    def stats(tag):return Counter((k,w,*box) for q in comp['rows'] for k,w,box,label in q[tag])
    prior,final=stats('previous'),stats('trial')
    assert Counter((k,'wires',*b) for site in raw.values() for k,*b in site['markers'])==Counter({k:n for k,n in prior.items() if k[1]=='wires'})
    rows=[]
    for net,site in raw.items():
        pin=site['pin'];cell=site['cell']+'_ASAP7_75t_R'
        part=lib.split('MACRO '+cell+'\n',1)[1].split('END '+cell,1)[0].split('PIN '+pin+'\n',1)[1].split('END '+pin,1)[0]
        assert 'LAYER M1 ;' in part
        layers=[tuple(round(float(x)*1000) for x in s.split()[1:5]) for s in part.splitlines() if s.strip().startswith('RECT ')]
        lx,ly=site['local_nm'];x,y=site['center_nm'];dx=site['dx_nm'];z=x+dx;u=site['opposite_nm']
        old,new=before['samples'][net],after['samples'][net]
        a=rectangle(x-9,y-9,x+9,y+9);b=rectangle(z-9,y-9,z+9,y+9)
        assert a in old['V1'] and b in new['V1'] and a not in new['V1'] and b not in old['V1'],net
        assert old['V2']==new['V2']
        assert all(covered(b,new[k]) for k in ['M1','M2','named']),net
        assert covered(rectangle(z-9,y-11,z+9,y+11),new['M1'])
        assert covered(rectangle(z-14,y-9,z+14,y+9),new['M2'])
        assert covered(rectangle(min(z,u)-9,y-9,max(z,u)+9,y+9),new['M2'])
        if site['stacked']:assert a in new['V2'] and covered(a,new['M2'])
        oldarea=pin_overlap(layers,lx,ly);newarea=pin_overlap(layers,lx+dx,ly)
        assert newarea>=oldarea>0,(net,oldarea,newarea)
        rows.append(dict(net=net,instance=site['instance'],pin=pin,local_x=[lx,lx+dx],v1_overlap_nm2=[oldarea,newarea]))
    def wire(r):return dict(Counter(k for k,w,*_ in r.elements() if w=='wires'))
    assert wire(prior)=={'M1.S.2':7,'V1.S.4':10}
    summary=dict(contacts_checked=len(rows),contacts=rows,before_by_rule=wire(prior),after_by_rule=wire(final),
                 all_new=(final-prior).total(),all_removed=(prior-final).total(),eligible_for_full_trial=not (final-prior) and not wire(final),
                 added_markers=list((final-prior).elements()),removed_markers=list((prior-final).elements()),
                 lef_sha256=sha(lef),tech_sha256=sha(tech),**{k:v for k,v in comp.items() if k!='rows'})
    print('Final 16-site local trial',summary['after_by_rule'],summary['all_new'],summary['all_removed'],flush=True)
    (d/'summary.json').write_text(json.dumps(summary,indent=1)+'\n')
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
