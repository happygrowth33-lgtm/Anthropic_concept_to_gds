"""Make a provisional FP4 macro outline matching an elaborated 5-bit-tag tile."""
import argparse
import json
import re
from pathlib import Path

TILE = 'mac_tile_fp4_core'
BASE = Path('results/asap7') / TILE / 'base'
UNUSED = {f'{s}_tag[{i}]' for i in range(5, 8) for s in ('seg', 'y')}


def pins(ports):
    return {name if len(port['bits']) == 1 else f'{name}[{i}]'
            for name, port in ports.items() for i in range(len(port['bits']))}


def project(src, dst, tile):
    design = json.loads(tile.read_text())['modules'][TILE]
    ports = design['ports']
    assert len(ports['seg_tag']['bits']) == len(ports['y_tag']['bits']) == 5
    assert sum(c['type'] == 'pe_group_fp4' for c in design['cells'].values()) == 4
    want = pins(ports)
    assert len(want) == 6695
    old = src / BASE
    lef = (old / (TILE + '.lef')).read_text()
    lib = (old / (TILE + '_typ.lib')).read_text()
    lef_pins = lambda s: set(re.findall(r'^  PIN (\S+)$', s, re.M))
    lib_pins = lambda s: set(re.findall(r'\bpin\("([^"]+)"\)', s))
    assert lib_pins(lib) == want | UNUSED
    assert lef_pins(lef) == want | UNUSED | {'VSS', 'VDD'}
    for pin in sorted(UNUSED):
        tag = re.escape(pin)
        lef, n = re.subn(r'^  PIN ' + tag + r'\n.*?^  END ' + tag + r'\n', '', lef, flags=re.M | re.S)
        assert n == 1
        lib, n = re.subn(r'^    pin\("' + tag + r'"\) \{\n.*?^    \}\n', '', lib, flags=re.M | re.S)
        assert n == 1
    for bus in ('seg_tag', 'y_tag'):
        start = lib.index('  type ("' + bus + '") {')
        end = lib.index('\n  }', start)
        new_type = lib[start:end].replace('bit_width : 8;', 'bit_width : 5;').replace('bit_from : 7;', 'bit_from : 4;')
        assert 'bit_width : 5;' in new_type and 'bit_from : 4;' in new_type
        lib = lib[:start] + new_type + lib[end:]
    assert lib_pins(lib) == want and lef_pins(lef) == want | {'VSS', 'VDD'}
    assert all(x not in lib and x not in lef for x in UNUSED)
    out = dst / BASE
    out.mkdir(parents=True, exist_ok=False)
    (out / (TILE + '.lef')).write_text(lef)
    (out / (TILE + '_typ.lib')).write_text(lib)
    print('OUTLINE', len(want), 'signal pins retained per tile, 6 removed, no GDS')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('src', type=Path)
    p.add_argument('dst', type=Path)
    p.add_argument('tile', type=Path)
    args = p.parse_args()
    project(args.src, args.dst, args.tile)
