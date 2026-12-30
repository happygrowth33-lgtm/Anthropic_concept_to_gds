"""Apply the local geometry test to a separate reference DEF, only on net326."""
import difflib
import hashlib
import json
import re
import sys
from pathlib import Path

changes = {
    '+ ROUTED M3 ( 22833 67116 ) ( * 67260 )': '+ ROUTED M3 ( 22761 67116 ) ( * 67260 )',
    'NEW M4 ( 22833 67116 ) ( 23340 * )': 'NEW M4 ( 22761 67116 ) ( 23340 * )',
    'NEW M4 ( 22761 67260 ) ( 22833 * )': None,
    'NEW M3 ( 22833 67260 ) VIA34': None,
    'NEW M3 ( 22833 67116 ) VIA34': 'NEW M3 ( 22761 67116 ) VIA34',
    'NEW M4 ( 22833 67260 ) RECT ( 20 -12 53 12 )': None,
    'NEW M4 ( 22833 67260 ) RECT ( 53 -12 82 12 )': None
}


def edit(data):
    head, start, rest = data.partition(b'    - net326 ( ')
    assert start and b'DESIGN weight_stage_ctl ;' in head and b'UNITS DISTANCE MICRONS 1000 ;' in head
    net, delim, suffix = rest.partition(b';\n')
    assert delim and b'    - net326 ( ' not in suffix and suffix.endswith(b'END DESIGN\n')
    text = (start + net + delim).decode()
    lines = text.splitlines(keepends=True)
    assert '( _150343__327 L )' in lines[0]
    assert 'NEW M3 ( 22761 67260 ) VIA34' in text
    assert 'NEW M3 ( 22761 67260 ) ( * 69003 )' in text
    assert 'NEW M4 ( 22380 67260 ) ( 22761 * )' in text
    seen = []
    result = []
    for line in lines:
        token = line.strip()
        if token in changes:
            seen.append(token)
            if changes[token] is None:
                continue
            line = line.replace(token, changes[token])
        result.append(line)
    assert sorted(seen) == sorted(changes)
    assert lines[0] == result[0] and lines[-1] == result[-1]
    assert sum(1 for l in lines if 'VIA34' in l) == 1 + sum(1 for l in result if 'VIA34' in l)
    assert all('22833 67' not in l for l in result)
    new = head + ''.join(result).encode() + suffix
    diff = ''.join(difflib.unified_diff(lines, result, fromfile='original/net326', tofile='direct/net326'))
    info = dict(sha256_before=hashlib.sha256(data).hexdigest(),
                sha256_after=hashlib.sha256(new).hexdigest(),
                unmodified_prefix_bytes=len(head), unmodified_suffix_bytes=len(suffix),
                changed_net='net326', terminals=lines[0].strip(), removed_VIA34=1,
                changed_lines=3, deleted_lines=4)
    return new, diff, info


if __name__ == '__main__':
    source, target = map(Path, sys.argv[1:])
    assert not target.exists()
    updated, patch, report = edit(source.read_bytes())
    target.write_bytes(updated)
    target.with_suffix('.diff').write_text(patch)
    target.with_suffix('.json').write_text(json.dumps(report, indent=2)+'\n')
    print('DEF', report['changed_net'], report['sha256_after'])
