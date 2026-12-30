"""Exercise the connectivity and edge-usage checks on real trial rows."""
from pathlib import Path
import sys
from audit import trace, read_rows


def reject(records):
    try:
        trace(records,True)
    except AssertionError:
        return
    raise AssertionError('accepted a broken tree')


def test(folder):
    a,b=[read_rows(folder/name) for name in ['original.tsv','trial.tsv']]
    assert set(a)==set(b) and len(a)==69
    for key,records in b.items():
        _,_,original_pins,length=trace(a[key])
        _,_,pins,new_length=trace(records,True)
        assert original_pins==pins and new_length<=length
        idx=next(i for i,(l,h,t,*_) in enumerate(records) if h>l and not t)
        reject(records[:idx]+records[idx+1:])
        reject(records+[records[idx]])
        j=next(i for i,(l,h,*_) in enumerate(records) if h==l)
        skew=list(records[j])
        skew[4]+=1
        reject(records[:j]+[tuple(skew)]+records[j+1:])
    print('Checked 69 trees. Rejected 69 missing links, 69 duplicates and 69 off-grid segments.')


if __name__=='__main__':
    if not __debug__:raise ValueError('requires assertions')
    test(Path(sys.argv[1]))
