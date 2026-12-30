"""Exclude M4 in the top-level power grid, then reconcile both edges."""
from pathlib import Path
import csv,json,sys
import numpy as np
from align import DATA, READER, OFFSET, optimal, measure

def main(hd):
    d=hd/'windows'
    assert (d/'parent_m4.ok').exists()
    # Require at least 24 nm spacing for a signal rectangle extending 12 nm each side.
    available=[np.loadtxt(d/'scan'/b/'free_nm.txt',dtype=np.int64) for b in (DATA,READER)]
    joint=np.intersect1d(*available)
    safe=np.ones(len(joint),dtype=bool)
    with (d/'parent_m4.tsv').open() as f:
        pads=list(csv.DictReader(f,delimiter='\t'))
    assert pads
    for row in pads:
        x1,y1,x2,y2=[int(row[k]) for k in ('x1','y1','x2','y2')]
        if x2<=431052-24 or x1>=432948+24:continue
        safe &= (joint+OFFSET<=y1-36) | (joint+OFFSET>=y2+36)
    free=joint[safe]
    used=[]
    for y in free:
        if not used or y>=used[-1]+144: used.append(y)
    assigned=[]
    for b in (DATA, READER):
        with (d/'joint'/b/'pins.tsv').open() as f:
            plan=list(csv.reader(f,delimiter='\t'))
        assigned.append(plan)
    assert [p[0] for p in assigned[0]]==[p[0] for p in assigned[1]]
    data,reader=[np.array([int(p[1]) for p in rows]) for rows in assigned]
    assert len(used)>=len(data)
    new=optimal(reader,free,144)
    assert len(new)==len(set(new))==1425 and min(np.diff(new))>=144
    result=measure(new,new,data,reader)
    result.update(free_after_parent=len(free),max_capacity_at_144nm=len(used),parent_shapes=len(pads),
                  shared_tracks=len(joint),max_reader_shift_nm=int(max(abs(new-reader))),
                  max_data_shift_nm=int(max(abs(new-data))))
    for b,prior in zip([DATA,READER],assigned):
        dest=d/'guarded'/b
        dest.mkdir(exist_ok=True,parents=True)
        with (dest/'pins.tsv').open('w') as f:
            for p,y in zip(prior,new):print(p[0],p[1],y,file=f,sep='\t')
    (d/'guarded/strategy.json').write_text(json.dumps(result,indent=2)+'\n')
    np.savetxt(d/'guarded/tracks_nm.txt',free,fmt='%d')
    print('Available',len(free),'capacity',len(used),'placed',len(new),'worst reader displacement',result['max_reader_shift_nm'])

if __name__=='__main__':
    main(Path(sys.argv[1]))
