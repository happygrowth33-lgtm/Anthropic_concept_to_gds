"""Use the next free M6 routing track above the congested via pair."""
from pathlib import Path
import sys
from pass6 import launch
from pass4 import generate


def grid(name, body):
    new = launch(name, body)
    if name == 'u_wr.u_ld.u_enc1.i_data[95]':
        assert new.count('206576') == 5
        return new.replace('206576', '206992').replace(
            'M5 ( 107148 206992 ) ( * 206844 )', 'M5 ( 107148 206844 ) ( * 206992 )')
    return new


if __name__ == '__main__':
    generate(*map(Path, sys.argv[1:]), grid)
