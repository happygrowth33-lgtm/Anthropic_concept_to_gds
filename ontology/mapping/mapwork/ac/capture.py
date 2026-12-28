"""Snapshot and validate reviewed lines against Git, including sparse checkouts."""
import hashlib
import json
import subprocess
from pathlib import Path

BASE = 'c7a349799b765724603b5a0f43693a98dc12babf'
HERE = Path(__file__).resolve().parent
PREFIX = {'h': 'hbf/hbf_', 'u': 'ucie/', 's': 'soc/', 'l': 'link/'}


def expand(ref):
    path, number = ref.rsplit(':', 1)
    if ':' in path:
        key, name = path.split(':')
        path = 'rtl/' + PREFIX[key] + name + '.sv'
    return path, int(number)


def reviews():
    seen = set()
    for line in (HERE / 'criteria.txt').read_text().splitlines():
        if not line or line.startswith('#'):
            continue
        key, status, refs, notes, criterion = line.split('|')
        if key in seen or not notes or not criterion:
            raise ValueError(key)
        seen.add(key)
        yield key, status, [] if refs == '-' else refs.split(), notes, criterion


def capture():
    raw = {}
    lines = {}
    if __package__:
        from .qualification.catalogue import git_refs
    else:
        from qualification.catalogue import git_refs
    for key,refs in [(k,r) for k,_,r,*_ in reviews()]+list(git_refs()):
        for ref in refs:
            path, n = expand(ref)
            if path not in raw:
                raw[path] = subprocess.check_output(['git', 'show', BASE + ':' + path])
            excerpt = raw[path].decode().splitlines()[n - 1].strip()
            if not excerpt:
                print('Empty line', key, ref)
            lines[ref] = excerpt
    return dict(commit=BASE, sha256={k:hashlib.sha256(v).hexdigest() for k,v in raw.items()}, lines=lines)


if __name__ == '__main__':
    (HERE / 'sources.json').write_text(json.dumps(capture(), ensure_ascii=False, indent=2)+'\n')
