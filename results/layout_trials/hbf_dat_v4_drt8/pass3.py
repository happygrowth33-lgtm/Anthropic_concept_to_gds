"""Reroute the remaining shorts, keeping the two previously tested detours."""
import hashlib
from pathlib import Path
import sys

from selected import update, ref, base, create
from pass2 import edits
from pair import reroute


def path(key):
    return [tuple(map(int, line.split())) for line in (base / (key + '.txt')).read_text().splitlines()]


def proposal(name, body):
    assert hashlib.sha256(body.encode()).hexdigest() == ref[name]
    if name == 'net20962':
        return update(body, [18,27,28,29,30,31,33,53,63,64,65,66,67],
                      [(6,105232,229840)] + path('c-q20')[1:])
    if name == 'net30675':
        return update(body, edits[name][1], path('d-q25'))
    if name == 'u_wr.u_ld.u_enc1.i_data[69]':
        return update(body, edits[name][1] + [13,29], [(4,107577,208428)] + path('e-q50')[7:])
    if name == 'u_wr.u_ld.u_enc1.i_data[95]':
        return update(body, edits[name][1] + [41,89], path('f-q38')[:-3] + [(3,107325,208188)])
    return reroute(name, body)


if __name__ == '__main__':
    create(*map(Path, sys.argv[1:]), proposal)
