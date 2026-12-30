"""Avoid the M5 line end on the return path and retain the other accepted detours."""
from pass4 import generate, detour
from pass2 import edits
from pass3 import path
from selected import update, ref
from pathlib import Path
import hashlib
import sys


def candidate(name, body):
    if name == 'net30675':
        return body
    if name == 'u_wr.u_ld.u_enc1.i_data[95]':
        assert hashlib.sha256(body.encode()).hexdigest() == ref[name]
        selected = [(layer, x, 206576 if y == 206544 else y) for layer,x,y in path('f-q38')[:-3]]
        return update(body, edits[name][1] + [41,89], selected + [(3,107325,208188)])
    return detour(name, body)


if __name__ == '__main__':
    generate(*map(Path, sys.argv[1:]), candidate)
