"""Move only the internal part of each blocked M7 through signal."""
from pathlib import Path
import sys,csv
folder=Path(sys.argv[1])
lines=list(csv.DictReader((folder/'bypass.tsv').open(),delimiter='\t'))
taken={int(r['x_nm']) for r in lines}
assert len(lines)==len(taken)==2048
straps=[tuple(map(int,l.split()[1::2])) for l in (folder/'straps.tsv').read_text().splitlines()]
assert len(straps)==238
def gap(x):return min(max(l-x-16,x-16-r) for l,r in straps)
result=[]
for row in lines:
    x=int(row['x_nm'])
    assert gap(x)==int(row['pdn_gap_nm']) and (gap(x)>=72)==(row['status']=='direct')
    if row['status']=='direct':continue
    # Via pairs should be at least two tracks apart on both horizontal segments.
    alt=next(x+64*k*i for k in range(2,33) for i in (1,-1)
         if 16<x+64*k*i<243984 and x+64*k*i not in taken and gap(x+64*k*i)>=72)
    result.append((row['net'],x,alt,208,134544,gap(alt)))
    taken.add(alt)
xs=sorted(taken)
assert len(result)==30 and min(b-a for a,b in zip(xs,xs[1:]))>=64
segments=sorted((min(x,y),max(x,y)) for _,x,y,*_ in result)
assert min(c-b for (a,b),(c,d) in zip(segments,segments[1:]))>=128
with (folder/'jogs.tsv').open('w') as fh:
    fh.write('net\tx_nm\tvia_x_nm\tlower_nm\tupper_nm\tpdn_gap_nm\n')
    for r in result:fh.write('\t'.join(map(str,r))+'\n')
print('JOGS',len(result),'MAX_SHIFT_NM',max(b-a for a,b in segments),'ADDED_NM',sum((b-a)*2 for a,b in segments))
