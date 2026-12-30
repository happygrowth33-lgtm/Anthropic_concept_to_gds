"""Compare the same check.tcl and library/source digests for each pair of runs."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def sha(fn):
    with fn.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def read(corner,folder,revised,digest):
    raw=folder/('probe.log' if revised else corner+'.log')
    text=raw.read_text()
    meta=folder/(corner+'.json')
    manifest=json.loads(meta.read_text())
    info=manifest['inputs']
    assert manifest['block']=='hbf_dat' and manifest['corner']==corner
    assert info['check.tcl']==sha(folder/'check.tcl')
    assert info['5_1_grt.odb']==digest['baseline_odb_sha256']
    assert info['route.guide']==digest['saved']['original_guide_sha256']
    if revised:
        assert info.pop('guided_odb')==digest['trial_odb_sha256']
    assert not re.search(r'^\[ERROR|stopping only this trial',text,re.M)
    assert f'GRT_DONE hbf_dat {corner} ' in text and f'GRT_VALIDATED hbf_dat {corner} {sha(meta)}' in text
    assert 'finished 0 peak MiB' in text
    metrics={k:float(v) for k,v in re.findall(r'^GRT_ESTIMATE asap7 hbf_dat '+corner+r' (\w+) ([-\d.]+)$',text,re.M)}
    assert metrics['check_ps']==1000 and metrics['registers']==13990
    values=re.search(r'GRT_OWN\ntns max ([-\d.]+)\ntns min ([-\d.]+)\nworst slack max ([-\d.]+)\nworst slack min ([-\d.]+)',text)
    rule=re.search(r'GRT_RULE\ntns max ([-\d.]+)\nworst slack max ([-\d.]+)',text)
    pins={k:dict(limit=float(limit),actual=float(actual)) for k,limit,actual in
          re.findall(r'^GRT_OVER slew (\S+)\s+([\d.]+)\s+([\d.]+)\s+',text,re.M)}
    assert len(pins)==metrics['slew_violations']
    data=dict(zip(['own_setup_tns','own_hold_tns','own_setup_ps','hold_ps','common_setup_tns','common_setup_ps'],
                  map(float,values.groups()+rule.groups())))
    for k in ('cap_violations','slew_violations','fanout_violations','tree_min_ps','tree_max_ps','setup_reg_ps','setup_thru_ps','clock_slew_at_macros_ps'):
        data[k]=metrics[k]
    for a,b in [('own_setup_ps','setup_wns_ps'),('hold_ps','hold_wns_ps')]:
        assert abs(data[a]-metrics[b])<0.051
    worst=re.search(r'^max slew\n\s*Pin\s+Limit\s+Slew\s+Slack\s*\n-+\n(\S+)\s+([\d.]+)\s+([\d.]+)\s+([-\d.]+)',text,re.M)
    assert worst and float(worst[2])==320
    data.update(worst_slew_pin=worst[1],slew_limit_ps=float(worst[2]),
                worst_slew_ps=float(worst[3]),slew_margin_ps=float(worst[4]))
    assert bool(pins)==(data['slew_margin_ps']<0)
    warnings=sorted(r for r in text.splitlines() if r.startswith('[WARNING'))
    return info,data,pins,warnings,sha(raw)


def compare(ref,work,output,requested):
    measured=json.loads((output/'resources.json').read_text())
    result={}
    for corner in requested:
        previous,x,left,w1,h1=read(corner,ref,False,measured)
        current,y,right,w2,h2=read(corner,work/'check'/corner,True,measured)
        assert current==previous and w1==w2
        common=sorted(set(left)&set(right))
        result[corner]=dict(baseline=x,modified=y,cleared=len(set(left)-set(right)),
            new=sorted(set(right)-set(left)),persistent=common,remaining=right,
            input_hashes_equal_except_guide_db=True,unchanged_warnings=len(w1),
            original_log_sha256=h1,trial_log_sha256=h2)
        print(corner,len(left),'to',len(right),'common',x['common_setup_ps'],y['common_setup_ps'],
              'hold',x['hold_ps'],y['hold_ps'],'new',len(set(right)-set(left)))
    (output/'timing.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':
    if not __debug__:raise ValueError('requires assertions')
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('ref','work','output'):p.add_argument(key,type=Path)
    p.add_argument('requested',nargs='+',choices=['TT','SS','FF'])
    compare(**vars(p.parse_args()))
