"""Build and cross-check two signal abstracts for the channel wiring trial."""
import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'npu_strip_tag5'))
from audit_pins import read_child, read_lef

MACROS = ('npu_strip', 'npu_flash_end')


def make_abstracts(folder, out):
    out.mkdir(parents=True, exist_ok=True)
    stats = {}
    movement = Counter()
    for name in MACROS:
        src = Path('lay/npu/outl') / name / 'results/asap7' / name / 'base' / f'{name}.lef'
        oldsize, old = read_lef(src)
        size, updated = read_child(folder / (name + '.txt'))
        assert old.keys() == updated.keys(), (name, len(old), len(updated), sorted(old.keys() ^ updated.keys())[:10])
        assert oldsize[0] == size[0] == 649728
        assert (oldsize[1], size[1]) == ((6596256, 6596160) if name == 'npu_strip' else (1346544, 1346544))
        # These abstracts are for independent signal geometry only. Supply models
        # and obstructions are left out, since they have not yet been verified.
        lines = [
            'VERSION 5.8 ;', 'BUSBITCHARS "[]" ;', 'DIVIDERCHAR "/" ;',
            'UNITS', '  DATABASE MICRONS 1000 ;', 'END UNITS',
            f'MACRO {name}', f'  FOREIGN {name} 0 0 ;', '  CLASS BLOCK ;',
            f'  SIZE {size[0]/1000:.3f} BY {size[1]/1000:.3f} ;', '  SYMMETRY X Y ;'
        ]
        moved = 0
        for pin, geom in sorted(updated.items()):
            direction, layer, x0, y0, x1, y1 = geom
            assert old[pin][0] == direction and direction in ('INPUT','OUTPUT')
            assert 0 <= x0 < x1 <= size[0] and 0 <= y0 < y1 <= size[1], (pin, geom)
            if old[pin] != geom:
                moved += 1
                movement[name, pin.split('[')[0], old[pin][1], layer, x0-old[pin][2], y0-old[pin][3]] += 1
            coords = ' '.join(f'{z/1000:.3f}' for z in [x0,y0,x1,y1])
            lines.extend([f'  PIN {pin}', f'    DIRECTION {direction} ;', '    USE SIGNAL ;',
                          '    PORT', f'      LAYER {layer} ;', f'        RECT  {coords} ;',
                          '    END', f'  END {pin}'])
        lines.extend([f'END {name}', 'END LIBRARY'])
        dst = out / f'{name}.lef'
        dst.write_text('\n'.join(lines)+'\n')
        # Parse the emitted rectangles back independently of the input DB text.
        found = {}
        for p, d, l, xy in re.findall(
            r'^  PIN (\S+)\n +DIRECTION (\S+) ;\n +USE SIGNAL ;\n +PORT\n +LAYER (M\d+) ;\n +RECT +([\d. ]+) ;', dst.read_text(), re.M):
            assert p not in found
            found[p] = (d,l,*(round(float(s)*1000) for s in xy.split()))
        assert found == updated
        stats[name] = dict(size_nm=size, old_size_nm=oldsize, signal_pins=len(found), changed=moved)
    with (out/'channel_pin_deltas.csv').open('w', newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['block','port','old_layer','new_layer','dx_nm','dy_nm','count'])
        for k,v in sorted(movement.items()):
            w.writerow([*k,v])
    (out/'channel_pin_summary.json').write_text(json.dumps(stats,indent=2)+'\n')
    return stats


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pins', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    print(make_abstracts(args.pins,args.out))
