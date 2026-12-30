"""Audit strip pin locations against child DBs and check internal pin pairs in nm."""
import argparse
import csv
import fnmatch
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from project_outline import TILE, UNUSED

BLOCKS = [TILE, 'npu_act_seg', 'npu_hbm_end', 'npu_spine', 'npu_mid_core', 'npu_edge_a', 'npu_edge_b']


def nm(x):
    return round(1000 * float(x))


def read_lef(path):
    raw = path.read_text()
    size = tuple(map(nm, re.search(r'^  SIZE (\S+) BY (\S+) ;', raw, re.M).groups()))
    pins = {}
    for p, direction, layer, xy in re.findall(
        r'^  PIN (\S+)\n\s+DIRECTION (\S+) ;\n\s+USE (?:CLOCK|SIGNAL) ;\n\s+PORT\n\s+LAYER (M\d+) ;\n\s+RECT\s+([-\d. ]+) ;', raw, re.M):
        assert p not in pins
        pins[p] = (direction, layer, *map(nm, xy.split()))
    assert len(pins) + 2 == raw.count('\n  PIN ')
    return size, pins


def read_child(path):
    lines = path.read_text().splitlines()
    assert lines[0] == 'UNITS 1000' and lines[1].startswith('SIZE ') and lines[-1].startswith('DONE ')
    pins = {}
    for row in lines[2:-1]:
        _, name, direction, layer, *xy = row.split()
        assert name not in pins and len(xy) == 4
        pins[name] = (direction, layer, *map(int, xy))
    assert int(lines[-1].split()[1]) == len(pins)
    return tuple(map(int, lines[1].split()[1:])), pins


def audit(src, out):
    delta, totals, old, new = Counter(), {}, {}, {}
    for b in BLOCKS:
        size, a = read_lef(Path('lay/npu/outl') / b / 'results/asap7' / b / 'base' / (b + '.lef'))
        key = 'npu_edge_a_corner' if b == 'npu_edge_a' else b
        actual, d = read_child(src / (key + '.txt'))
        assert a.keys() == d.keys(), (b, len(a), len(d))
        if b == TILE:
            for pin in UNUSED:
                del a[pin], d[pin]
        count = 0
        for name, (io, layer, x0, y0, x1, y1) in a.items():
            dr, l, u, v, s, t = d[name]
            assert io == dr, (name, io, dr)
            if a[name] != d[name]:
                count += 1
                delta[b, name.split('[')[0], layer, l, u-x0, v-y0, s-x1, t-y1] += 1
        totals[b] = dict(original_nm=size, actual_nm=actual, checked=len(a), changed=count)
        old[b] = (size, a)
        new[b] = (actual, d)
    out.mkdir(exist_ok=True, parents=True)
    with (out / 'pin_deltas.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['block','port','old_layer','new_layer','dx0_nm','dy0_nm','dx1_nm','dy1_nm','count'])
        for k, v in sorted(delta.items()):
            w.writerow([*k, v])
    (out / 'pin_summary.json').write_text(json.dumps(totals, indent=2) + '\n')
    return old, new


def check_pairs(m, models, out):
    by_bit, alias = defaultdict(list), {}
    plans = [s.split() for s in Path('flow/npu_strip_place.txt').read_text().splitlines() if s and s[0] != '#']
    for c in m['cells'].values():
        if c['type'] != '$buf':
            continue
        con = c['connections']
        assert len(con['Y']) == len(con['A'])
        alias.update(zip(con['Y'], con['A']))
    def root(bit):
        for _ in range(20):
            if bit not in alias:
                return bit
            bit = alias[bit]
        raise ValueError('alias loop')
    external = {root(bit) for port in m['ports'].values() for bit in port['bits']}
    n = 0
    for i, c in m['cells'].items():
        b = c['type']
        if b == '$buf':
            continue
        n += 1
        (_, x, y, rot), = [q for q in plans if fnmatch.fnmatchcase(i, q[0])]
        assert rot in ('R0', 'MX')
        size, pins = models[b]
        for port, bits in c['connections'].items():
            for ix, net in enumerate(bits):
                pin = f'{port}[{ix}]' if len(bits) > 1 else port
                direction, l, x0, y0, x1, y1 = pins[pin]
                px, py = (x0+x1)//2, (y0+y1)//2
                if rot == 'MX':
                    py = size[1]-py
                key = root(net)
                assert isinstance(key, int), (i, pin, key)
                by_bit[key].append((i, pin, direction, l, nm(x)+px, nm(y)+py))
    assert n == len(plans) == 15
    stats = Counter()
    problems = []
    for bit, pins in by_bit.items():
        if bit in external:
            assert len(pins) == 1, (bit, pins)
            stats['external'] += 1
            continue
        if len(pins) == 1:
            assert pins[0][2] == 'OUTPUT', pins
            stats['unused_output'] += 1
            continue
        if len(pins) != 2:
            raise ValueError((bit, pins))
        a, b = pins
        assert {a[2], b[2]} == {'INPUT', 'OUTPUT'}
        h1, h2 = [x[3] in ('M4', 'M6', 'M8') for x in (a,b)]
        dx, dy = b[4]-a[4], b[5]-a[5]
        if a[3] == b[3] and (dy == 0 if h1 else dx == 0):
            stats['parallel_aligned'] += 1
        elif h1 != h2:
            stats['orthogonal'] += 1
        elif h1 and a[3] != b[3]:
            stats['two_horizontal_layers'] += 1
        else:
            stats['misaligned'] += 1
            problems.append([*a, *b, dx, dy])
    with out.open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow([f'{k}_{s}' for s in ['a','b'] for k in ('instance','pin','direction','layer','x_nm','y_nm')] + ['dx_nm','dy_nm'])
        w.writerows(problems)
    return stats


if __name__ == '__main__':
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument('pins', type=Path)
    arg.add_argument('strip', type=Path)
    arg.add_argument('out', type=Path)
    opts = arg.parse_args()
    models = audit(opts.pins, opts.out)
    design = json.loads(opts.strip.read_text())['modules']['npu_strip']
    report = {label:check_pairs(design, model, opts.out / (label + '_errors.csv'))
              for label, model in zip(('outline','checkpoint'), models)}
    (opts.out / 'pair_summary.json').write_text(json.dumps(report, indent=2) + '\n')
    print(report)
