"""Map Hold1 FF violations to buffer sites on those data paths and test VIA12 access."""
import hashlib
import json
from collections import Counter
from pathlib import Path
import re
import sys

from contacts import shapes


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def covered(x, y, rects):
    return sum(any(x0 <= i < x1 and y0 <= j < y1 for x0,y0,x1,y1 in rects)
               for i in range(x-9, x+9) for j in range(y-9, y+9))


def main(src, lef, log, record, dest, script):
    original, target = 'BUFx2_ASAP7_75t_R', 'HB2xp67_ASAP7_75t_R'
    before, after = shapes(lef, original), shapes(lef, target)
    assert all(before[p] == after[p] for p in ('VDD','VSS'))
    ff = json.loads(record.read_text())
    assert ff['sha256']['run.log'] == sha(log) and ff['corner']=='FF'
    segments = log.read_text().split('NEGATIVE_INTERNAL_PATHS\n')[1].split('END_INTERNAL_PATHS')[0]
    data = segments.split('Startpoint: ')[1:]
    paths = ff['example_failing_paths']
    assert len(data) == len(paths) == len({x['pin'] for x in paths}) == 37
    buffers = {}
    for row, path in zip(paths, data):
        assert row['delay']=='min' and row['pin'] in path
        line = path.split('data arrival time')[0].split(row['start']+'/Q')[-1]
        entries = re.findall(r' (hold\d+)/Y \(BUFx2_ASAP7_75t_R\)',line)
        for inst in entries:
            assert inst not in buffers
            buffers[inst] = row['pin']
        row['buffers'] = entries
    locations, access = {}, {}
    with src.open('rb') as f:
        for line in f:
            if line.startswith(b'END COMPONENTS'):
                break
            if line.startswith(b'    - hold'):
                name, master, x, y, orient = re.search(rb'^    - (hold\d+) (\S+).*?\( (\d+) (\d+) \) (\w+) ;',line).groups()
                name = name.decode()
                if name in buffers:
                    assert master.decode()==original and orient in (b'N',b'FS')
                    locations[name] = int(x), int(y), orient.decode()
        assert locations.keys()==buffers.keys()
        for line in f:
            if line.startswith(b'NETS '):
                break
        for line in f:
            if line.startswith(b'END NETS'):
                break
            if b'( hold' not in line:
                continue
            pins = [(a,b) for a,b in re.findall(r'\( (hold\d+) ([AY]) \)',line.decode()) if a in buffers]
            if not pins:
                continue
            net = bytearray(line)
            while not net.rstrip().endswith(b';'):
                net.extend(next(f))
            for name,pin in pins:
                x,y,ori = locations[name]
                vias = [(int(a)-x,int(b)-y) for a,b in re.findall(rb'\bM1 \( (\d+) (\d+) \) VIA12',net)]
                local = [(a,b if ori=='N' else 270-b) for a,b in vias if 0<a<270 and 0<b<270]
                assert local and (name,pin) not in access
                measurements = [[a,b,covered(a,b,before[pin]),covered(a,b,after[pin]),
                                 covered(a,b,after['A' if pin=='Y' else 'Y'])] for a,b in local]
                access[name,pin] = dict(net=line.split()[1].decode(), contacts=measurements,
                                        ok=all(old>0 and new>=old and wrong==0 for _,_,old,new,wrong in measurements))
    sites, chosen = {}, []
    for name in buffers:
        pins = {p:access[name,p] for p in ('A','Y')}
        sites[name] = dict(pin=buffers[name], at=locations[name], pins=pins,
                           eligible=all(p['ok'] for p in pins.values()))
    for path in paths:
        valid = [k for k in path['buffers'] if sites[k]['eligible']]
        if valid:
            chosen.append(valid[0])
            path['selected'] = valid[0]
    assert chosen and len(set(chosen))==len(chosen) and 'hold40648' not in chosen
    rows = []
    for inst in chosen:
        x,y,ori=locations[inst]
        rows.append(f"    {inst} {x} {y} {'MX' if ori=='FS' else 'R0'} {access[inst,'A']['net']} {access[inst,'Y']['net']}")
    script.write_text('set address_cells {\n'+'\n'.join(rows)+'\n}\n')
    result=dict(approved=False, check='FF', counts=dict(Counter(v['pin'].split('[')[0] for v in paths)),
                paths=paths, sites=sites, chosen=chosen,
                contacts='Local x and y (nm), old and trial 18 nm square overlap (nm^2), overlap with opposite pin (nm^2).',
                scope='At most one more delayed buffer per failing RAM address pin. Geometric pre-screen only. No assumed DRC waiver.',
                sha256={p.name:sha(p) for p in (src,lef,log,record,script)})
    dest.write_text(json.dumps(result, indent=2)+'\n')
    print('FF_SITES',len(buffers),len(chosen),chosen)


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
