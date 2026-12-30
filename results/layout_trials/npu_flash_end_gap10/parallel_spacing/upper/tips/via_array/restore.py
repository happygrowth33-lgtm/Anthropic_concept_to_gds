"""Generate or replay the combined E4 and 53 contact changes on the C3-U3 artifacts."""
from pathlib import Path
import argparse
import gzip
import hashlib
import json
import os
import tempfile

if not __debug__:
    raise RuntimeError('Use Python without -O')

basename = 'NPU-FLASH-END-C3-U3'
block_size = 65536


def sha256(file):
    with file.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def changes(offset, a, b):
    i = j = 0
    result = []
    with a.open('rb') as f, b.open('rb') as g:
        while True:
            f.seek(i)
            g.seek(j)
            x, y = f.read(block_size), g.read(block_size)
            if x == y:
                if not x:
                    break
                i += len(x)
                j += len(x)
                continue
            n = next((k for k, (u, v) in enumerate(zip(x, y)) if u != v), min(len(x), len(y)))
            if n:
                i += n
                j += n
                continue
            for d in (12, 48, 128, 256, 768, 2048, 8192, 32768):
                if d + 128 > len(x):
                    raise ValueError('No stable tail near EOF')
                key = x[d:d + 128]
                t = y.find(key)
                if t >= 0 and y.find(key, t + 1) == -1 and x.find(key) == d:
                    while d and t and x[d-1] == y[t-1]:
                        d -= 1
                        t -= 1
                    break
            else:
                raise ValueError(f'No short resynchronisation at {i}, {j}')
            assert len(x) >= 128 and (d or t)
            result.append([i + offset, x[:d].hex(), y[:t].hex()])
            i += d
            j += t
    return result


def make(base, trial, delta):
    data = {}
    for ext in ('def', 'gds'):
        a, b = (p / ('6_final.' + ext) for p in (base, trial))
        items = changes(0, a, b)
        data[ext] = dict(base=sha256(a), result=sha256(b), changes=items)
        print(ext, len(items), 'byte ranges')
    delta.write_text(json.dumps(data, indent=2) + '\n')


def replay(files, output, delta):
    output.mkdir(parents=True, exist_ok=True)
    data = json.loads(delta.read_text())
    assert set(data) == {'def', 'gds'}
    for ext, row in data.items():
        dst = output / (basename + '-E4-V53.' + ext)
        if dst.exists():
            raise FileExistsError(dst)
        h = hashlib.sha256()
        v = hashlib.sha256()
        raw = files / (basename + '.' + ext + '.gz')
        with tempfile.NamedTemporaryFile(dir=output) as g, gzip.open(raw, 'rb') as f:
            def copy(n=None):
                while n is None or n > 0:
                    a = f.read(block_size if n is None else min(block_size, n))
                    if not a:
                        assert n is None
                        return
                    h.update(a)
                    g.write(a)
                    v.update(a)
                    if n is not None:
                        n -= len(a)
            pos = 0
            for index, start, end in row['changes']:
                assert index >= pos
                copy(index - pos)
                old, new = bytes.fromhex(start), bytes.fromhex(end)
                assert f.read(len(old)) == old
                h.update(old)
                g.write(new)
                v.update(new)
                pos = index + len(old)
            copy()
            assert h.hexdigest() == row['base']
            assert v.hexdigest() == row['result']
            g.flush()
            os.link(g.name, dst)
        print(dst.name, v.hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('--make', action='store_true')
    parser.add_argument('--delta', type=Path, default=Path(__file__).resolve().with_name('delta.json'))
    args = parser.parse_args()
    (make if args.make else replay)(args.source, args.target, args.delta)
