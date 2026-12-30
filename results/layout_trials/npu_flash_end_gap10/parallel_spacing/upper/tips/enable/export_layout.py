"""Recover the full, uncompressed E4 and E4-V2 layouts without OpenROAD."""
import argparse
from pathlib import Path

from center import move
from delta import replay,basename
from verify_local import read


def build(source,out):
    if not __debug__:
        raise RuntimeError('Use assertions')
    replay(source,out,Path(__file__).resolve().with_name('delta.json'))
    for ext in ('def','gds'):
        reference = out / (basename+'-E4.'+ext)
        target = out / (basename+'-E4-V2.'+ext)
        expected = read('6_final.'+ext+'.json')
        actual = move(reference,target,-9,ext)
        assert expected['shift_nm'] == actual['shift_nm'] == -9
        for field in ('before','after'):
            assert expected[field] == actual[field]
        assert expected['changes'] == [list(z) for z in actual['changes']]
        print(target.name,actual['after'])


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Folder containing both C3-U3 .gz files')
    parser.add_argument('destination', type=Path, help='New empty folder with at least 1 GB free')
    args = parser.parse_args()
    args.destination.mkdir(parents=True,exist_ok=True)
    if any(args.destination.iterdir()):
        raise ValueError('Expected a new empty output folder')
    build(args.directory,args.destination)
