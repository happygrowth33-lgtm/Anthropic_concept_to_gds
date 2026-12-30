"""Reconcile facing M4 pins in an isolated copy with fixed reader coordinates."""
import os, sys, csv, json
from pathlib import Path
import numpy as np
from collections import Counter

DATA, READER = 'hbf_dat', 'hbf_rd_core'
OFFSET, GAP = 129600, 1812  # common origin, pin-centre separation in nm

def optimal(target, free, pitch, penalty=0):
    """Minimum absolute offset plus a per-jog penalty, no swaps or pitch reduction."""
    # prev[j] is the last allowed index before j. -1 indicates no legal choice.
    prev = np.searchsorted(free, free-pitch, side='right')-1
    n, m = len(target), len(free)
    assert m < 32767
    back = np.full((n,m),-1,dtype=np.int16)
    infinity = 10**14
    idx = np.arange(m)
    for i,t in enumerate(target):
        cost = abs(free-t) + penalty*(free!=t)
        if i:
            vmin = np.minimum.accumulate(dp)
            pos = np.maximum.accumulate(np.where(dp==vmin,idx,-1))
            back[i] = np.where(prev>=0, pos[prev], -1)
            cost += np.where(prev>=0,vmin[prev],infinity)
        dp=cost
    j=int(dp.argmin())
    assert dp[j]<infinity
    out = np.empty(n,dtype=np.int64)
    for i in range(n-1,-1,-1):
        assert j>=0
        out[i]=free[j]
        j=back[i,j]
    assert min(np.diff(out))>=pitch
    return out

def measure(data,reader,old_d,old_r):
    diff=np.abs(data-reader)
    events=Counter()
    for a,b in zip(data,reader):
        if a!=b:
            events[min(a,b)]+=1
            events[max(a,b)]-=1
    load=peak=0
    for i in sorted(events):
        load += events[i]
        peak=max(peak,load)
    assert load==0
    return {k:int(v) for k,v in dict(nets=len(data),same_track=(diff==0).sum(),
        jog_total_nm=diff.sum(),max_jog_nm=diff.max(),peak_crossings=peak,
        distance_nm=diff.sum()+len(data)*GAP,dat_min_pitch_nm=min(np.diff(data)),
        reader_min_pitch_nm=min(np.diff(reader)),moved_dat=(data!=old_d).sum(),
        moved_reader=(reader!=old_r).sum(),dat_displacement_nm=abs(data-old_d).sum(),
        reader_displacement_nm=abs(reader-old_r).sum()).items()}

def main(dir_,stage):
    work=dir_/'windows'
    free=[]
    for b in [DATA,READER]:
        f=np.loadtxt(work/'scan'/b/'free_nm.txt',dtype=np.int64)
        assert min(np.diff(f))>=48 and np.all(f%48==12) and min(f)>=11000 and max(f)<=250000
        free.append(f)
    common=np.intersect1d(*free)
    with (dir_/('compare-'+stage)/'pairs.csv').open() as fp:
        rows=[row for row in csv.DictReader(fp) if row['first']==DATA and row['second']==READER
              and int(row['x1_nm'])-int(row['x2_nm'])==GAP and int(row['original_nm'])==GAP]
    rows.sort(key=lambda r:int(r['y1_nm']))
    assert len(rows)==1425==len(set(row['first_pin'] for row in rows))
    assert all(row['first_pin']==row['second_pin'] for row in rows)
    data,rd=[np.array([int(row[k])-OFFSET for row in rows]) for k in ('y1_nm','y2_nm')]
    # Reconstruct both sets of actual coordinates from the original uniformly spread window.
    for x,f in zip([data,rd],free):
        n=len(x)
        assert np.array_equal(x,f[::-1][np.arange(n)*(len(f)-1)//(n-1)][::-1])
    result=dict(source=stage,nm_per_track=48,free_dat=len(free[0]),free_reader=len(free[1]),
        shared_tracks=len(common),reader_legal_on_dat=int(np.isin(rd,free[0]).sum()),
        existing=measure(data,rd,data,rd))
    pitch=min(np.diff(data))
    opts={'fixed':(optimal(rd,free[0],pitch),rd),
          'matched':(optimal(rd,free[0],pitch,10**9),rd)}
    joint=optimal(rd,common,pitch)
    opts['joint']=(joint,joint)
    for strategy,(newd,newr) in opts.items():
        result[strategy]=measure(newd,newr,data,rd)
        for b,old,new,legal in zip((DATA,READER),(data,rd),(newd,newr),free):
            assert np.all(np.isin(new,legal))
            folder=work/strategy/b
            folder.mkdir(exist_ok=True,parents=True)
            with (folder/'pins.tsv').open('w') as o:
                for row,previous,now in zip(rows,old,new):
                    print(row['first_pin'],previous,now,sep='\t',file=o)
    (work/'alignment.json').write_text(json.dumps(result,indent=2)+'\n')
    for key,x in result.items():
        if isinstance(x,dict):
            print(key,x['same_track'], x['jog_total_nm'],x['max_jog_nm'],x['peak_crossings'],x['moved_dat'],x['moved_reader'])
if __name__=='__main__':
    main(Path(sys.argv[1]),sys.argv[2])
