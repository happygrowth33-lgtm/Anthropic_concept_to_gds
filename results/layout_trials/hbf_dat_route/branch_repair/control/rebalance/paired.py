"""Audit global-route trials. Compare one max and one min check per memory pin.
Keep the block sample separate from the overlapping through-cell groups.
"""
from pathlib import Path
import csv
import re
import json
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parents[1] / 'edge_51/corners'))
from screen import sep, timing

if not __debug__:
    raise RuntimeError('Keep assertions enabled')


def groups(log, c, cells):
    out = {}
    for cell in sorted(cells) + (['block'] if c=='SS' else []):
        for mode in (['max'] if cell=='block' else ['max', 'min']):
            label = ' '.join([c, cell, mode])
            tag = 'CONTROL_GROUP ' + label + ' '
            [stat] = [s[len(tag):] for s in log.splitlines() if s.startswith(tag)]
            total, unique, bad, limit = map(int,stat.split())
            paths = {}
            for row in log.splitlines():
                if not row.startswith('CONTROL_PATH '+label+' '):
                    continue
                _,_,_,_,slack,a,b = row.split()
                assert b not in paths
                paths[b] = (float(slack),a)
            assert unique == total == len(paths) > 0
            assert bad == sum(v[0] < 0 for v in paths.values())
            if cell == 'block':
                assert limit == 1536 and total <= 3*limit
            else:
                assert limit == 4096 and total < limit
            out[cell,mode] = paths
    return out


def cross(log,c):
    assert 'CROSS_COMPLETE '+c in log
    out = {}
    for net in ('net20906','net23877'):
        for mode in ('max','min'):
            label = ' '.join([c, net, mode])
            assert 'CROSS_COUNT '+label+' 1\n' in log
            [row] = [s for s in log.splitlines() if s.startswith('CROSS_PATH '+label+' ')]
            _,_,_,_,v,a,b = row.split()
            out[net,mode] = {b:(float(v),a)}
    return out


def values(p):
    worst = min(p, key=lambda k:p[k][0])
    return dict(paths=len(p),worst_ps=p[worst][0],start=p[worst][1],end=worst,
                failing=sum(v[0]<0 for v in p.values()))


def run(work, out, corners):
    meta=json.loads((work/'checked.json').read_text())
    assert meta['placement'] and meta['unchanged_guides']
    monitored={'_065708_','_065720_','place20576','place22114'}
    assert set(meta['edits']) in (monitored,monitored-{'place22114'})
    assert meta['pin_count']==(14 if len(meta['edits'])==4 else 12)
    assert meta['boolean_proofs']==['SS','TT','FF']
    stats, checks, changed = {}, [], []
    for c in corners:
        pair=[]
        for role,which in [('before','parent'),('after','trial')]:
            folder = work/'comparison'/(c+'-'+role)
            text=(folder/'probe.log').read_text()
            assert 'EST-0026' not in text and 'CONTROL_COMPLETE '+c in text
            expected=meta[which+'_odb_sha256']
            assert 'BRANCH_CONTROL_VERIFIED '+role+' '+c+' '+expected in text
            inputs=json.loads((folder/(c+'.json')).read_text())['inputs']
            record=dict(baseline_odb_sha256=inputs['5_1_grt.odb'],
                        saved=dict(original_guide_sha256=inputs['route.guide']),
                        trial_odb_sha256=expected)
            info,m,p,w,h=timing.read(c,folder,True,record)
            assert not p or m['slew_violations']>0
            groupset = {**groups(text,c,monitored),**sep(text,c),**cross(text,c)}
            pair.append((info,m,w,h,groupset))
        (i,x,w,h,left),(j,y,q,k,right)=pair
        assert i==j and w==q and left.keys()==right.keys()
        result = dict(before=x,after=y,log_sha256=[h,k],tcl_sha256=i['check.tcl'],
                      same_warnings=len(w),groups={})
        for key,src in left.items():
            name,sense=key
            dst=right[key]
            if name != 'block':
                assert src.keys()==dst.keys(),(c,key,len(src),len(dst))
            a,b=values(src),values(dst)
            same=src.keys() & dst.keys()
            diff=[p for p in sorted(same) if src[p]!=dst[p]]
            sa={p for p,v in src.items() if v[0]<0}
            sb={p for p,v in dst.items() if v[0]<0}
            report=dict(before=a,after=b,changed=len(diff),matched=len(same),
                        different_launch=sum(src[p][1]!=dst[p][1] for p in same),
                        removed_negative=len(sa-sb),added_negative=len(sb-sa))
            result['groups'][name+'_'+sense]=report
            if name in ('BUS','ENABLE','net20906','net23877'):
                assert not report['different_launch']
                for p in sorted(same):
                    checks.append([c,name,sense,src[p][1],p,src[p][0],dst[p][0]])
            for p in diff:
                changed.append([c,name,sense,p,src[p][1],dst[p][1],src[p][0],dst[p][0]])
        memory=[s for s in checks if s[0]==c and s[1] in ('BUS','ENABLE')]
        assert len(memory)==194
        result['memory_checks']=len(memory)
        for role,num in [('before',5),('after',6)]:
            result['memory_'+role]=dict(min_ps=min(row[num] for row in memory),
                                        failures=sum(row[num]<0 for row in memory))
        stats[c]=result
        print(c, 'WNS',x['common_setup_ps'],y['common_setup_ps'],
              'TNS',x['common_setup_tns'],y['common_setup_tns'],
              'hold',x['hold_ps'],y['hold_ps'],'SRAM',result['memory_after'])
        if c=='SS':
            for name,v in result['groups'].items():
                if name.endswith('_max'):
                    print(name,*(v[r]['worst_ps'] for r in ('before','after')),
                          'failed',*(v[r]['failing'] for r in ('before','after')))
    if set(corners)=={'SS','TT','FF'} or corners==['SS']:
        out.mkdir(parents=True,exist_ok=True)
        (out/'timing.json').write_text(json.dumps(stats,indent=2)+'\n')
        for file,labels,lines in [
            ('pins','corner kind sense launch capture before_ps after_ps',checks),
            ('delta','corner kind sense capture launch_before launch_after before_ps after_ps',changed)]:
            with (out/(file+'.csv')).open('w',newline='') as f:
                w=csv.writer(f,lineterminator='\n')
                w.writerow(labels.split())
                w.writerows(lines)


if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3:] or ['SS','FF','TT'])
