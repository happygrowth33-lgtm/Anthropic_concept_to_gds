"""Exclude every changed instance associated with an unmatched routing terminal."""
from pathlib import Path
import re
import sys


def refine(where):
    issues=(where/'missing.log').read_text().splitlines()
    terms={re.fullmatch(r'\[WARNING EST-0026\] Missing route to pin (\S+) in net \S+\.',s)[1] for s in issues}
    assert len(terms)==4
    skip={v.split('/')[0] for v in terms}
    assert skip=={'_065704_','place24999'}
    lines=(where/'initial.tsv').read_text().splitlines(keepends=True)
    chosen=[s for s in lines if s.split()[0] not in skip]
    assert len(chosen)==17 and len(lines)==19
    (where/'changes.tsv').write_text(''.join(chosen))


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    refine(Path(sys.argv[1]))
