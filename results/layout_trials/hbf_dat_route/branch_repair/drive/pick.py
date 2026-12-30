"""Scope the second trial to the RAM legs with a measured setup miss and the new control path."""
from pathlib import Path
import csv
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import cone


def pick(work,out):
    tree=cone.trace(work/'physical'/'after.v')
    with (work/'endpoints.csv').open() as fp:
        misses=[r for r in csv.DictReader(fp) if r['corner']=='SS' and float(r['after_setup'])<0]
    assert len(misses)==7 and {r['column'] for r in misses}=={'3'}
    names=set()
    for row in misses:
        path=tree[int(row['bit'])]['paths'][row['pin'].split('/')[0]]
        for inst,k,*_ in path:
            if k.startswith(('BUFx2_','BUFx3_','BUFx6f_')):names.add(inst)
    names.update(['place24999','place24998','_065549_','_065704_','_065971_'])
    (out/'pick.txt').write_text('\n'.join(sorted(names))+'\n')
    print('TARGETS',len(names))


if __name__=='__main__':
    if not __debug__:raise ValueError('enable assertions')
    pick(*map(Path,sys.argv[1:]))
