"""Cross-check the HBF DAT trial GDS against the post-filler DEF on the exact DBU grid."""
from collections import Counter
from pathlib import Path
from decimal import Decimal
from hashlib import sha256
import re
import sys
import json

import klayout.db as kdb


def digest(path):
    h = sha256()
    with path.open('rb') as data:
        for block in iter(lambda: data.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def sizes(lefs, units):
    result = {}
    for lef in lefs:
        macro = None
        for line in lef.read_text().splitlines():
            fields = line.split()
            if not fields:
                continue
            if fields[0] == 'MACRO':
                macro = fields[1]
            if macro is None:
                continue
            if fields == ["END", macro]:
                macro = None
                continue
            if fields[0] == 'ORIGIN':
                assert not any(map(Decimal, fields[1:3])), (macro, line)
            if fields[0] == 'SIZE' and fields[2] == 'BY':
                dims = [Decimal(fields[i])*units for i in (1, 3)]
                assert all(int(d) == d for d in dims)
                result[macro] = tuple(map(int, dims))
    return result


def measure(def_path, gds, standard, ram_dir):
    ram = {'ram2p_2048x128': 8, 'ram2p_256x14': 1, 'ram2p_256x29': 1, 'ram2p_64x64m': 1}
    placements = Counter()
    via_sites = Counter()
    ram_boxes = []
    comp = re.compile(rb'    - (\S+) (\S+).*?\+ (?:PLACED|FIXED) \( (-?\d+) (-?\d+) \) (N|FN|FS|S) ;')
    via = re.compile(rb'\( (-?\d+) (-?\d+)(?: -?\d+)? \) ((?:VIA[0-9]|via[0-9]|v7_bars_)\w*)')
    start = re.compile(rb'\) (?:VIA[0-9]|via[0-9]|v7_bars_)')
    lef = [standard] + [ram_dir / (master+'.lef') for master in ram]
    with def_path.open('rb') as f:
        for row in f:
            if row.startswith(b'UNITS DISTANCE MICRONS '):
                units = int(row.split()[3])
            if row.startswith(b'DIEAREA '):
                die = list(map(int, re.findall(rb'-?\d+', row)))
            if row.startswith(b'COMPONENTS '):
                count = int(row.split()[1])
                break
        dims = sizes(lef, units)
        assert units == 1000 and die == [0, 0, 209952, 803520]
        for row in f:
            if row.startswith(b'END COMPONENTS'):
                break
            if not row.strip():
                continue
            match = comp.fullmatch(row.rstrip())
            assert match, row[:160]
            name, master, x, y, ori = match.groups()
            master = sys.intern(master.decode())
            x, y = int(x), int(y)
            width, height = dims[master]
            right, upper = ori in (b'FN', b'S'), ori in (b'FS', b'S')
            placements[(master, x + right*width, y + upper*height, 2*right, right != upper)] += 1
            if master in ram:
                ram_boxes.append(dict(name=name.decode().replace('\\', ''), master=master,
                                      rect_nm=[x, y, x+width, y+height], orient=ori.decode()))
        for row in f:
            if b') via' not in row and b') VIA' not in row and b') v7_' not in row:
                continue
            sites = via.findall(row)
            assert len(sites) == len(start.findall(row)), row[:200]
            for x, y, name in sites:
                via_sites[(sys.intern('VIA_'+name.decode()), int(x), int(y))] += 1
    assert count == sum(placements.values()) == 226311
    assert Counter(v['master'] for v in ram_boxes) == ram
    print('DEF', count, len(ram_boxes), sum(via_sites.values()))
    layout = kdb.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    assert top.name == 'hbf_dat' and abs(layout.dbu-0.00025) < 1e-12
    scale = round(1/(layout.dbu*units))
    assert scale == 4
    bb = top.bbox()
    bbox = [bb.left, bb.bottom, bb.right, bb.top]
    assert bbox == [n*scale for n in die], bbox
    abstracts = {m: layout.cell(m).is_empty() for m in ram}
    print('SRAM', abstracts)
    cells, cuts = Counter(), Counter()
    for inst in top.each_inst():
        assert max(inst.na, inst.nb) <= 1 and not inst.is_complex()
        name, tr = inst.cell.name, inst.trans
        x, y = tr.disp.x, tr.disp.y
        assert not x % scale and not y % scale, (name, x, y)
        x, y = x//scale, y//scale
        if name.startswith('VIA_'):
            assert tr.angle == 0 and not tr.is_mirror()
            key, sites = (name, x, y), via_sites
            cuts[name] += 1
        else:
            key, sites = (name, x, y, tr.angle, tr.is_mirror()), placements
            cells[name] += 1
        assert sites[key] > 0, ('unexpected instance', key)
        sites[key] -= 1
        if sites[key] == 0:
            del sites[key]
    assert not placements and not via_sites, (len(placements), len(via_sites))
    assert sum(cells.values()) == count
    print('GDS', sum(cells.values()), sum(cuts.values()))
    return dict(top=top.name, die_um=[v/units for v in die], dbu_um=layout.dbu, nm_per_def_unit=1000/units,
                component_placements_and_orientations=sum(cells.values()), via_origins=sum(cuts.values()),
                component_masters=dict(sorted(cells.items())), via_masters=dict(sorted(cuts.items())),
                ram_boxes=ram_boxes, empty_ram_cells=abstracts, def_sha256=digest(def_path), gds_sha256=digest(gds),
                lef_sha256={p.name:digest(p) for p in lef}, approved=False,
                scope='Exact multiset of master, placement, orientation and via origins. SRAM details excluded.')


if __name__ == '__main__':
    def_path, gds, standard, ram_dir, out = map(Path, sys.argv[1:])
    out.write_text(json.dumps(measure(def_path, gds, standard, ram_dir), indent=2)+'\n')
