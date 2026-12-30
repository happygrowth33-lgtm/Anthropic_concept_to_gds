"""Turn from the original M2 launch before the SRAM corridor."""
import hashlib
import sys
from pathlib import Path
from pass5 import candidate
from pass4 import generate
from pass2 import edits
from pass3 import path
from selected import update, ref


def launch(name, body):
    if name == 'net30675':
        assert hashlib.sha256(body.encode()).hexdigest() == ref[name]
        first = [(2,106839,189189),(2,106929,189189),(3,106929,189189)]
        return update(body, edits[name][1] + [6,7,8,45,46,47], first + path('d-q50')[9:])
    return candidate(name, body)


if __name__ == '__main__':
    generate(*map(Path, sys.argv[1:]), launch)
