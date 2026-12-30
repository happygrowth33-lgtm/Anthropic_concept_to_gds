"""Resolve the connectivity check's isolated pieces to preexisting DEF routing patches."""
import hashlib
import json
from pathlib import Path
import re
import sys


def routes(path, targets):
    nets = {}
    with path.open('rb') as data:
        for line in data:
            if line.startswith(b'NETS '):
                break
        for line in data:
            if not line.startswith(b'    - '):
                continue
            key = line.split()[1].decode().replace('\\', '')
            if key in targets:
                assert key not in nets
                net = bytearray(line)
                while not net.rstrip().endswith(b';'):
                    net.extend(next(data))
                nets[key] = bytes(net)
                if len(nets) == len(targets):
                    break
    assert nets.keys() == targets
    return nets


def patch_boxes(net, layer):
    pattern = rb'NEW ' + layer.encode() + rb' \( (\d+) (\d+) \) RECT \( (-?\d+) (-?\d+) (-?\d+) (-?\d+) \)'
    for row in re.findall(pattern, net):
        x, y, a, b, c, d = map(int, row)
        yield x+a, y+b, x+c, y+d


def audit(original, modified, filled, measurements, out):
    trial = json.loads((measurements.parent.parent/'measured/seventh.json').read_text())
    conn = json.loads((measurements/'connect.json').read_text())
    targets = {'net22190':('M4',194344,89856), 'splitnet__115043__33288':('M5',103728,119497)}
    assert conn['clean'] and conn['crumbs'] == len(targets) == len(conn['crumbs_at'])
    assert not targets.keys() & trial['nets'].keys()
    orig = routes(original, targets.keys())
    assert orig == routes(modified, targets.keys()) == routes(filled, targets.keys())
    records = []
    for net, (layer, x, y) in targets.items():
        ref = f'{net} on {layer} at {x/1000:.3f},{y/1000:.3f}'
        assert ref in conn['crumbs_at']
        pair = [box for box in patch_boxes(orig[net], layer) if box[:2] == (x,y) or
                (layer == 'M4' and box[2:] == (x,y+24)) or (layer == 'M5' and box[2:] == (x+24,y))]
        assert len(pair) == 2
        box = [min(b[i] for b in pair) if i < 2 else max(b[i] for b in pair) for i in range(4)]
        w, h = box[2]-box[0], box[3]-box[1]
        assert sum((b[2]-b[0])*(b[3]-b[1]) for b in pair) == w*h == 2016
        records.append(dict(net=net, layer=layer, def_rectangles_nm=pair, combined_nm=box,
                            combined_size_nm=[w,h], def_net_sha256=hashlib.sha256(orig[net]).hexdigest()))
    out.write_text(json.dumps(dict(unchanged_in_original_trial_and_fill=True, outside_eight_changed_nets=True,
        patches=records, longest_single_rect_nm=round(conn['longest_crumb_um']*1000),
        scope='Isolated routing metal. Each piece comprises two adjacent DEF patch rectangles. No connected endpoint was lost.'),
        indent=2)+'\n')


if __name__ == '__main__':
    audit(*map(Path, sys.argv[1:]))
