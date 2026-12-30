"""Compare every record outside the two M2 access changes, including net terminals."""
from collections import Counter
import json,shutil
from pathlib import Path
import review
from trunk import landings
from review import measure

def verify_adjustment(t,source,change,folder,db):
    for f in ('route.ok','inputs','check.ok','extract.ok'):measure.verify(source/f)
    base=review.base(source)
    updated=review.base(t)
    parent=review.root/'measured/upper'
    doc=json.loads((parent/'summary.json').read_text())
    repair=json.loads((change/'plan.json').read_text())
    assert not doc['approved'] and not doc['exported_gds']
    assert doc['extracted_nets']==29320 and doc['swaps']==20
    assert all(measure.sha(base/k)==v for k,v in doc['digests'].items())
    assert repair['parent_def_sha256']==doc['digests']['6_final.def']
    assert all(measure.sha(updated/f)==doc['digests'][f] for f in ('6_final.v','6_final.sdc'))
    assert all(measure.sha(folder/f)==measure.sha(parent/f) for f in ['plan.json','wires.tsv','sites.txt'])
    assert measure.sha(folder/'sites.txt')==measure.sha(change/'sites.txt')
    plan=repair['plan']
    focus={p['net'] for p in plan}
    assert focus=={'upper_004_n','upper_015_n'} and len(plan)==2
    original=landings.sites
    try:
        landings.sites=dict.fromkeys(focus)
        old,h1=landings.parse(base/'6_final.def')
        now,h2=landings.parse(updated/'6_final.def')
    finally:
        landings.sites=original
    assert h1==h2
    delta=0
    groups={}
    for p in plan:
        net=p['net']
        sy,ty=p['source_y_nm'],p['trial_y_nm']
        assert (sy,ty)=={'upper_004_n':(58203,58239),'upper_015_n':(35415,35487)}[net]
        assert Counter(old[net])==Counter(map(tuple,p['before']))
        assert Counter(now[net])==Counter(map(tuple,p['after']))
        assert Counter(now[net])==Counter(tuple(str(ty) if n==str(sy) else n for n in row) for row in old[net])
        diff=Counter(now[net])-Counter(old[net])
        assert Counter((r[0],r[3]) for r in diff.elements())==Counter([
            ('M1','via'),('M2','via'),('M2','wire'),('M3','wire')])
        def vertical(records):
            return sum(abs(int(r[5])-int(r[2])) for r in records if r[0]=='M3' and r[3]=='wire')
        delta+=vertical(now[net])-vertical(old[net])
        g=p['group']
        assert doc['regions'][g]['markers']==p['prior_markers']==3
        groups[g]=dict(net=net,before_nm=sy,after_nm=ty,previous_markers=p['prior_markers'])
    assert delta==36
    db.mkdir(exist_ok=True)
    for f in ('wires.tsv','plan.json'):shutil.copyfile(change/f,db/('changes_'+f))
    stats={k:doc[k] for k in ('unmodified_nets','unchanged_signals_sha256','unchanged_geometry_sha256',
        'components','logic_instances','added_vias','power_connections_verified','m2_added_nm','m3_added_nm','m4_removed_nm')}
    stats['m3_added_nm']+=delta
    stats['access_repair']=dict(parent_def_sha256=repair['parent_def_sha256'],other_records_sha256=h1,
                               unchanged_signal_nets=29320-len(focus),added_m3_nm=delta,changes=groups)
    print('ACCESS_REVIEW',h1,len(focus),delta,flush=True)
    return stats
