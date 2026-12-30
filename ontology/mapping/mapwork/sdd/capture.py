"""Freeze the product decisions, RTL control points and physical reports with the design."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys

if __package__:
    from ac.capture import BASE
else:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from ac.capture import BASE

HERE=Path(__file__).resolve().parent


def records(name):
    for line in (HERE/(name+'.psv')).read_text().splitlines():
        if line and not line.startswith('#'):
            yield line.split('|')


def snapshot():
    raw={}
    def lines(path):
        if path not in raw:
            raw[path]=subprocess.check_output(['git','show',BASE+':'+path])
        return raw[path].decode().splitlines()
    needed={k for *_,keys in records('architecture') for k in keys.split()}
    loc={}
    for n,line in enumerate(lines('ontology/objects.toml'),1):
        m=re.fullmatch(r'id\s*=\s*"([^"]+)"\s*',line)
        if m and m[1] in needed:
            loc[m[1]]=n
    assert needed==set(loc),needed-set(loc)
    control={}
    for ref in [r[-1] for r in records('operations')]+[r[3] for r in records('inputs')]:
        if ref!='-':
            f,n=ref.split(':')
            control[ref]=lines(f)[int(n)-1].strip()
            assert control[ref]
    layouts={}
    for n,line in enumerate(lines('docs/layout_state.md'),1):
        if not line.startswith('| [\x60'):
            continue
        label,_,stage,cells,_,clock,violations,run=map(str.strip,line.strip().strip('|').split('|'))
        block=label.split(chr(96))[1]
        assert block not in layouts
        layouts[block]=[n,stage.strip('*'),cells,clock,violations,run.strip(chr(96))]
    assert len(layouts)>40
    return dict(commit=BASE,object_lines=loc,control=control,layouts=layouts,
                sha256={p:hashlib.sha256(b).hexdigest() for p,b in raw.items()})


if __name__=='__main__':
    (HERE/'evidence.json').write_text(json.dumps(snapshot(),ensure_ascii=False,indent=2)+'\n')
