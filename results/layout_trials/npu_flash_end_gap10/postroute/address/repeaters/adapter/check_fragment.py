"""Locate the isolated M2 pair on e_d[1252] and compare earlier trial DEFs.

Each signed offset is relative to its own DEF routing point. Preserve the
extent of the pair separately from the largest single rectangle in connect.py.
"""
from pathlib import Path
import hashlib
import json
import re
import sys
import zipfile

NET = rb'u_rd.e_d\[1252\]'


def scan(zfile):
    rec = False
    data = []
    with zipfile.ZipFile(zfile) as z, z.open('layout/6_final.def') as stream:
        for line in stream:
            if line.startswith(b'UNITS DISTANCE MICRONS '):
                assert int(line.split()[3]) == 1000
            if line.startswith(b'    - ' + NET + b' '):
                rec = True
            if rec:
                data.append(line)
                if line.rstrip().endswith(b';'):
                    break
    assert data and data[-1].rstrip().endswith(b';')
    matches = re.findall(rb'M2 \( (\d+) (\d+) \) RECT \( (-?\d+) (-?\d+) (-?\d+) (-?\d+) \)', b''.join(data))
    rects = []
    for match in matches:
        x, y, dx, dy, ex, ey = map(int, match)
        if 314000 <= x + dx < 314100 and 50900 <= y + dy < 51000:
            rects.append([x+dx, y+dy, x+ex, y+ey])
    return {'file': zfile.name, 'route_sha256': hashlib.sha256(b''.join(data)).hexdigest(),
            'rectangles_nm': sorted(rects)}


if __name__ == '__main__':
    root = Path(sys.argv[1])
    data = [scan(root / ('NPU-flash-' + stage + '-layout-trial.zip')) for stage in
            ['clock', 'M1', 'west', 'M4', 'output', 'return42', 'adapter']]
    assert data[-1]['rectangles_nm'] == [[314050,50940,314059,50958], [314059,50940,314087,50958]]
    report = dict(net=r'u_rd.e_d[1252]', layer='M2', single_max_nm=28, joined_extent_nm=[37,18],
                  scope='Read-only DEF history. The connect report counts this as one piece, with no open or short.',
                  cases=data)
    Path(sys.argv[2]).write_text(json.dumps(report, indent=2)+'\n')
    print('FRAGMENT',[(row['file'].split('-')[2],row['route_sha256'][:10],len(row['rectangles_nm'])) for row in data])
