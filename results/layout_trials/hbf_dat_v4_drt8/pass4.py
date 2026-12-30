"""Use the adjacent free M7 track on a short vertical segment to separate two via stacks."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

from selected import update, ref, base, create
from pass2 import edits
from pass3 import proposal, path


def detour(name, body):
    if name == 'net28759':
        assert hashlib.sha256(body.encode()).hexdigest() == '22182a6897cc438257ae6761c70f92b964e57bb68e915e8a8e37e5c5192993e0'
        assert body.count('108176') == 5
        return body.replace('108176', '108112')
    assert hashlib.sha256(body.encode()).hexdigest() == ref[name]
    if name == 'net38876':
        return update(body, [86,88,177], path('b-q38'))
    if name == 'net30675':
        return update(body, edits[name][1], path('d-q50'))
    if name == 'u_wr.u_ld.u_enc1.i_data[95]':
        return update(body, edits[name][1], path('f-q30'))
    return proposal(name, body)


def generate(src, dest, edit):
    with TemporaryDirectory(dir=dest) as temp:
        signals = Path(temp)
        for f in src.iterdir():
            (signals / f.name).write_bytes(f.read_bytes())
        (signals / 'net28759').write_bytes((base / 'net28759.def').read_bytes())
        create(signals, dest, edit)


if __name__ == '__main__':
    generate(*map(Path, sys.argv[1:]), detour)
