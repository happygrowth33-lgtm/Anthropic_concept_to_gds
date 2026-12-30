"""Compare the full SPEF net sections. Skip changes to filler names outside of routed nets."""
from pathlib import Path
import hashlib
import json
import re
import sys

if not __debug__:
    raise RuntimeError('Use Python without -O')

def names(f, ids):
    names = {}
    for line in f:
        if line.startswith(b'*D_NET '):
            assert names.keys() == ids
            return line, names
        k = line.partition(b' ')[0]
        if k in ids:
            assert k not in names
            names[k] = line.split()[1].decode()
    raise ValueError('No net section')


def check(a,b):
    ids = {b'*34700', b'*34786', b'*34793', b'*34822'}
    changed = []
    total = 0
    normalized = hashlib.sha256()
    with a.open('rb') as f,b.open('rb') as g:
        first,left = names(f,ids)
        other,right = names(g,ids)
        assert first == other and left == right
        assert set(left.values()) == {'_13169_', '_13255_', '_13262_', '_13291_'}
        total += 1
        normalized.update(first)
        for x,y in zip(f,g,strict=True):
            total += x.startswith(b'*D_NET ')
            if x != y:
                match = re.fullmatch(rb'\*I (\*\d+):([AY]) [IO] \*D BUFx2_ASAP7_75t_R\n', x)
                assert match and x.replace(b'BUFx2_', b'BUFx4_') == y
                changed.append(left[match[1]] + '/' + match[2].decode())
            normalized.update(x)
    assert total == 29402
    assert sorted(changed) == sorted(k + '/' + p for k in left.values() for p in ('A','Y'))
    digests = []
    for p in (a,b):
        with p.open('rb') as f:
            digests.append(hashlib.file_digest(f,'sha256').hexdigest())
    return dict(spef_sha256=digests, d_net=total, model_changes=changed, reference_net_sha256=normalized.hexdigest())


if __name__ == '__main__':
    a,b,out = map(Path,sys.argv[1:])
    result = check(a,b)
    out.write_text(json.dumps(result,indent=2)+'\n')
    print('Checked',result['d_net'],'D_NET entries.',len(result['model_changes']),'model references changed.')
