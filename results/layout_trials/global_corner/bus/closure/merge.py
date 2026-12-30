"""Consolidate the exact last revision of each modified net for ORFS replay."""
import sys,csv
from pathlib import Path
from balance import groups,raw,require
def merge(work,bus,prior,out):
    out.mkdir(parents=True,exist_ok=True)
    assert not (out/'check.ok').exists()
    latest={}
    for folder in [prior/'capacity',prior/'fullchain',bus/'trim',bus/'hold',bus/'controls',work/'balanced',work/'slew',work/'upper']:
        require(folder/'short.ok')
        before=groups(folder/'original.tsv')
        after=groups(folder/'trial.tsv')
        for key in before:
            latest.pop(key,None)
        latest.update(after)
    removed={}
    for case in ['hold','controls']:
        for row in (bus/case/'cuts.tsv').read_text().splitlines():
            _,_,_,_,buf,net=row.split('\t')
            for a,b in zip(buf.split(','),net.split(','),strict=True):
                assert a not in removed
                removed[a]=b
    for row in (work/'balanced/changes.tsv').read_text().splitlines():
        f=row.split('\t')
        if f[0]=='CUT':removed[f[4]]=f[5]
    assert not set(removed.values())&set(latest)
    assert len(removed)==len(set(removed.values()))==4313
    (out/'removed.tsv').write_text(''.join(f'{a}\t{b}\n' for a,b in sorted(removed.items())))
    with (out/'merged.tsv').open('w') as f:
        w=csv.writer(f,delimiter='\t',lineterminator='\n')
        w.writerow('net layer via_layer terminal congested x1 y1 x2 y2'.split())
        for k,rows in sorted(latest.items()):w.writerows((k,*raw(r)) for r in rows)
    print('MERGED',len(removed),len(latest),sum(map(len,latest.values())))
if __name__=='__main__':merge(*map(Path,sys.argv[1:]))
