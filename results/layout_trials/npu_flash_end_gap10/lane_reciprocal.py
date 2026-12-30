"""Validate the nine bidirectional repeater trials against the parent control."""
import csv
import gzip
import json
import re
import sys
from pathlib import Path
from lane_parent_timing import dest,verify


def analyze(folder):
    inputs=verify(folder/'inputs.sha256')
    proof=verify(folder/'r2.ok')
    parent=json.loads((dest/'parent_paths.json').read_text())
    for f,digest in parent['inputs'].items():
        if f!='lane_parent_paths.tcl':
            assert inputs[f]==digest
    text=(folder/'r2.log').read_text()
    assert 'BRIDGE_COMPLETE' in text and 'finished 0 peak' in text and '[ERROR' not in text
    assert len(re.findall(r'^BRIDGE .+ 2$',text,re.M))==4
    rows=[]
    sites={}
    for strength,ratio,key,x,y,orientation in re.findall(r'^TEST_SITE (\w+) (\d+) (\w+) (\d+) (\d+) (\w+)$',text,re.M):
        trial=strength+'_'+ratio
        assert key not in sites.setdefault(trial,{})
        sites[trial][key]=[int(x),int(y),orientation]
    assert len(sites)==9
    for tag,part in re.findall(r'^MEASURE (\w+)\n(.*?)^END_MEASURE \1$',text,re.M|re.S):
        data=dict(trial=tag)
        for mode,kind in [('max','setup'),('min','hold')]:
            data[kind+'_ps']=float(re.search('^worst slack '+mode+r' (\S+)$',part,re.M)[1])
            data[kind+'_tns_ps']=float(re.search('^tns '+mode+r' (\S+)$',part,re.M)[1])
            signals=dict(re.findall('^WINDOW '+tag+' '+mode+r' (\w+) (\S+)$',part,re.M))
            assert set(signals)=={'valid0','valid3','write0','write3'}
            for name,v in sorted(signals.items()):
                data[name+'_'+kind+'_ps']=float(v)
        if tag!='reference':assert len(sites[tag])==4
        rows.append(data)
    assert [d['trial'] for d in rows]==['reference']+[a+'_'+b for a in ('12f','6f','3') for b in ('18','50','82')]
    original=rows[0]
    for tag in ('setup','hold'):
        for suffix,key in (('_ps','slack_ps'),('_tns_ps','tns_ps')):
            assert abs(original[tag+suffix]-parent[key]['max' if tag=='setup' else 'min'])<.0001
    best=max(rows[1:],key=lambda x:x['setup_ps'])
    decisions=[x['trial'] for x in rows if x['setup_ps']>original['setup_ps'] and x['hold_ps']>=0]
    summary=dict(scope='TT 1 GHz with placement RC on the four-clock-buffer, two-resized-driver parent. The trial repeaters were inserted on both directions of lanes 0 and 3. All sites passed check_placement. No routing, no acceptance.',inputs=inputs,log_sha256=proof['r2.log'],sites_nm=sites,original=original,best_alternative=best,better_with_nonnegative_hold=decisions)
    (dest/'reciprocal.json').write_text(json.dumps(summary,indent=2)+'\n')
    with (dest/'reciprocal.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(original),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    (dest/'reciprocal.log.gz').write_bytes(gzip.compress(text.encode(),mtime=0))
    print('Best',best,'better',decisions)


if __name__=='__main__':
    analyze(Path(sys.argv[1]))
