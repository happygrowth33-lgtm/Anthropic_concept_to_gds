"""Compare the exported guided database with the frozen original in database units."""
from pathlib import Path
import csv
import hashlib
import json
import itertools
import argparse
from collections import Counter,defaultdict
import numpy as np
from route import P, NX, NY, XMAX, YMAX, HERE, read_rows, load_grid, prepare, digest, read_masks


def files(path):
    with path.open() as fp:
        for key in fp:
            name=key.strip()
            assert next(fp).strip()=='('
            part=[]
            for row in fp:
                if row.strip()==')':
                    break
                part.append(row)
            else:raise ValueError('truncated guide')
            assert part
            yield name,part


def check_saved(folder,orig,trial):
    assert digest(folder/'before.v')==digest(folder/'after.v')
    assert 'PLACEMENT_OK' in (folder/'run.log').read_text()
    changed=set()
    count=total=0
    for (k,a),(h,b) in itertools.zip_longest(files(folder/'before.guide'),files(folder/'after.guide')):
        assert k==h
        if a==b:
            total+=len(a)
            count+=1
            continue
        assert k in orig and k not in changed
        for got,model in ((a,orig),(b,trial)):
            rects=sorted(f'{x} {y} {u} {v} M{l}\n' for l,m,t,c,x,y,u,v in model[k])
            assert sorted(got)==rects, k
        changed.add(k)
    assert changed==set(orig)==set(trial)
    return dict(unchanged_nets=count,unchanged_rectangles=total,changed_nets=len(changed),
                placement_checked=True,verilog_sha256=digest(folder/'before.v'),
                original_guide_sha256=digest(folder/'before.guide'),trial_guide_sha256=digest(folder/'after.guide'))


def trace(rows, check=False):
    # Expand to individual resource edges before testing the entire 3-D tree.
    edges=set()
    cuts=set()
    cells=defaultdict(set)
    pins=set()
    via=length=0
    def center(k,n,end):
        return (P*k + (end if k==n-1 else P*(k+1)))/2
    def connect(u,v):
        assert u!=v and v not in cells[u]
        cells[u].add(v)
        cells[v].add(u)
    for l,m,t,c,x,y,u,v in rows:
        assert 1<=l<=m<=7 and not c and x%P==0 and y%P==0
        assert 0<=x<u<=XMAX and 0<=y<v<=YMAX
        assert (u%P==0 or u==XMAX) and (v%P==0 or v==YMAX)
        a,b=x//P,y//P
        right=(u//P if u<XMAX else NX)-1
        top=(v//P if v<YMAX else NY)-1
        if t:
            assert (l,m)==(1,2)
            pins.add((a,b,l))
        if l!=m:
            assert m==l+1 and (a,b)==(right,top)
            via+=1
            cuts.add((a,b,l))
            connect((a,b,l),(a,b,m))
        elif l%2==0:
            assert b==top and right>a
            length+=center(right,NX,XMAX)-center(a,NX,XMAX)
            for i in range(a,right):
                connect((i,b,l),(i+1,b,l))
                edges.add((i,b,l))
        else:
            assert a==right and top>b and l>=3
            length+=center(top,NY,YMAX)-center(b,NY,YMAX)
            for j in range(b,top):
                connect((a,j,l),(a,j+1,l))
                edges.add((a,j,l))
    if check:
        seen=set()
        stack=[next(iter(pins))]
        while stack:
            p=stack.pop()
            if p in seen:continue
            seen.add(p)
            stack.extend(cells[p]-seen)
        assert set(cells)==seen and len(seen)==len(edges)+len(cuts)+1
        assert pins=={k for k,v in cells.items() if len(v)==1}
    return edges, cuts, pins, length


def summarize(original,chosen,source):
    # Reconstruct edge demand as a delta. Preserve every other net and the
    # baseline reservations. The estimate excludes detailed via/access rules.
    cap,used=load_grid(source)
    cap=cap.astype(np.int32).reshape(6,NY,NX)
    used=used.astype(np.int32).reshape(6,NY,NX)
    next_use=used.copy()
    mask=read_masks().reshape(NY,NX)
    hist={'before':Counter(),'after':Counter()}
    def local(k):return 189<=k[0]<=192 and 300<=k[1]<405
    def touch(k):
        x,y,l=k
        return l<=4 and bool(mask[y,x] or mask[y+l%2,x+(1-l%2)])
    detail=[]
    for key,base in sorted(original.items()):
        trial=chosen[key]
        assert sorted(r for r in base if r[2])==sorted(r for r in trial if r[2])
        one=trace(base)
        two=trace(trial,True)
        assert one[2]==two[2]
        assert not any(touch(k) for k in two[0])
        assert not any(l<=4 and mask[y,x] for x,y,l in two[1])
        assert len(one[0])>=len(two[0]) and len(one[1])>=len(two[1])
        line=[key,len(one[2])]
        for label,(edges,cuts,pins,wl),sign in [('before',one,-1),('after',two,1)]:
            hot=sum(local(k) and k[2]==6 for k in edges)
            transitions=sum(map(local,cuts))
            hist[label].update(edge_count=len(edges),via_steps=len(cuts),
                       terminal_access=len(pins),length_nm=wl,M6_window_edges=hot,
                       window_via_steps=transitions,low_edges_touching_sram=sum(map(touch,edges)))
            for x,y,z in edges:
                next_use[z-2,y,x]+=sign*100
            line.extend([wl,len(cuts),hot,transitions])
        detail.append(line)
    assert np.min(next_use)>=0
    assert np.all(next_use<=np.maximum(cap,used))
    c=[]
    for i in range(6):
        a,b=np.maximum(0,used[i]-cap[i]),np.maximum(0,next_use[i]-cap[i])
        c.append(dict(layer=f'M{i+2}',overfull_before=int((a>0).sum()),overfull_after=int((b>0).sum()),
                      excess_before=float(a.sum()/100),excess_after=float(b.sum()/100),
                      increased_excess=int((b>a).sum())))
    hist['per_layer']=c
    hist['total']={k:sum(m[k] for m in c) for k in c[0] if k!='layer'}
    return hist,detail


def audit(work,folder,dest):
    source=work/'original'
    before,slew,markers=prepare(source)
    a=read_rows(folder/'original.tsv')
    b=read_rows(folder/'trial.tsv')
    assert set(a)==set(b) and all(rows==before[k] for k,rows in a.items())
    report,detail=summarize(a,b,source)
    print('RESOURCE',report['total'],dict(report['before']),dict(report['after']),flush=True)
    report['saved']=check_saved(folder,a,b)
    print('DATABASE',report['saved']['unchanged_nets'],report['saved']['unchanged_rectangles'],flush=True)
    report['slew_nets']=len(set(a)&set(slew))
    report['marker_nets']=len(set(a)&markers)
    report['scope']='Estimate from guide trees and original capacity reservations. Detailed DRC is pending.'
    report['baseline_odb_sha256']=(work/'inputs.sha').read_text().split()[0]
    report['trial_odb_sha256']=(work/'trial.sha').read_text().split()[0]
    report['grid_sha256']={f'M{n}':digest(source/f'M{n}.bin') for n in range(2,8)}
    report['records_before']=sum(map(len,a.values()))
    report['records_after']=sum(map(len,b.values()))
    snapshot=HERE.parent/'measured/iteration25.csv'
    inc=Counter()
    with snapshot.open() as fp:
        for row in csv.DictReader(fp):
            keys={k[4:] for k in row['sources'].split() if k.startswith('net:')}
            assert keys<=markers
            if keys & b.keys():inc[row['rule']]+=1
    report['markers_with_at_least_one_changed_net']=inc
    report['interim_marker_snapshot_pass']=26
    report['db_window_nm']=[189*P,300*P,193*P,405*P]
    dest.mkdir(exist_ok=True)
    with (dest/'routes.csv').open('w',newline='') as fp:
        writer=csv.writer(fp,lineterminator='\n')
        writer.writerow(['group','net','terminals']+[f'{f}_{suffix}' for suffix in ('before','after')
                          for f in ('guide_length_nm','via_steps','M6_window_edges','window_via_steps')])
        for rec in detail:writer.writerow([('slew' if rec[0] in slew else 'marker'),*rec])
    (dest/'resources.json').write_text(json.dumps(report,indent=2)+'\n')
    print('checked',len(b),'nets',dict(inc))


if __name__=='__main__':
    if not __debug__:raise ValueError('requires assertions')
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('work','folder','dest'):p.add_argument(arg,type=Path)
    audit(**vars(p.parse_args()))
