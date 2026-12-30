"""Refresh the seven signal-pin abstracts from exported checkpoints for an assembly trial."""
import argparse
import re
import shutil
from pathlib import Path

from audit_pins import BLOCKS, TILE, UNUSED, read_child, read_lef


def refresh(pins, tile5, dst):
    for name in BLOCKS:
        source = tile5 if name == TILE else Path('lay/npu/outl') / name
        path = Path('results/asap7') / name / 'base'
        lef = source / path / (name + '.lef')
        lib = source / path / (name + '_typ.lib')
        original, old = read_lef(lef)
        key = 'npu_edge_a_corner' if name == 'npu_edge_a' else name
        size, geom = read_child(pins / (key + '.txt'))
        if name == TILE:
            for pin in UNUSED:
                del geom[pin]
        assert old.keys() == geom.keys()
        new = lef.read_text()
        if original != size:
            # The old obstruction rectangles end at the old spine edge.
            assert name == 'npu_spine' and original == (5184,6594960) and size == (5184,6594864)
            new = new.replace('SIZE 5.184 BY 6594.96 ;','SIZE 5.184 BY 6594.864 ;')
            main, obs = new.split('\n  OBS\n')
            new = main + '\n  OBS\n' + obs.replace(' 6594.96 ;',' 6594.864 ;')
        def update(match):
            prefix, port, suffix = match.groups()
            direction, layer, *xy = geom[port]
            assert direction == old[port][0] and 0 <= xy[0] < xy[2] <= size[0]
            assert 0 <= xy[1] < xy[3] <= size[1]
            return prefix + layer + ' ;\n        RECT  ' + ' '.join(f'{n/1000:.3f}' for n in xy) + suffix
        pattern = (r'(^  PIN (\S+)\n\s+DIRECTION \S+ ;\n\s+USE (?:SIGNAL|CLOCK) ;\n'
                   r'\s+PORT\n\s+LAYER )M\d+ ;\n\s+RECT\s+[-\d. ]+( ;\n    END\n  END \S+)')
        new, count = re.subn(pattern, update, new, flags=re.M)
        assert count == len(geom), (name, count, len(geom))
        dest = dst / name / path
        dest.mkdir(parents=True, exist_ok=True)
        assert dest.resolve() != lef.parent.resolve()
        revised = dest / lef.name
        revised.write_text(new)
        assert read_lef(revised) == (size, geom)
        shutil.copy2(lib, dest / lib.name)
        print(name, count, 'pins matched')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('pins', type=Path)
    p.add_argument('tile5', type=Path)
    p.add_argument('dst', type=Path)
    a = p.parse_args()
    refresh(a.pins, a.tile5, a.dst)
