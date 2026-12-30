"""Identify every new wire centre outside the track arrays in the original DEF."""
from collections import defaultdict
from pathlib import Path
import json, re, sys
from verify import data, sha

if not __debug__:
    raise RuntimeError("Assertions required")


def track_check(src, edited, audit, output):
    proof = json.loads(audit.read_text())
    tracks = defaultdict(set)
    assert proof['original_def'] == sha(src / 'original.def')
    with (src / 'original.def').open() as stream:
        for line in stream:
            if line.startswith('COMPONENTS '):
                break
            if not line.startswith('TRACKS '):
                continue
            axis, start, count, step, layer = re.fullmatch(
                r'TRACKS ([XY]) (\d+) DO (\d+) STEP (\d+) LAYER (M\d+|Pad) ;', line.strip()).groups()
            start, count, step = map(int, (start, count, step))
            tracks[layer,axis].update(range(start, start+count*step, step))
    assert tracks
    misplaced = []
    total = 0
    for key in proof['nets']:
        f = src / 'signals' / key
        if not f.exists():
            f = Path(__file__).parent / 'candidates' / (key+'.def')
        new = edited / (key+'.route')
        assert [sha(f),sha(new)] == json.loads((edited / 'changes.json').read_text())[key]
        for layer,x,y,kind,u,v,c,d in (data(new.read_text()) - data(f.read_text())).elements():
            if kind != 'wire':
                continue
            total += 1
            assert (x == u) != (y == v)
            axis, value = ('X',int(x)) if x == u else ('Y',int(y))
            grid = tracks[layer,axis]
            assert grid and (axis=='X') == (int(layer[1:]) % 2 == 1)
            if value not in grid:
                offset = min(abs(value-g) for g in grid)
                misplaced.append(dict(net=key,layer=layer,axis=axis,coordinate_nm=value,
                                      offset_nm=offset,length_nm=abs(int(x)-int(u))+abs(int(y)-int(v))))
    record = dict(trial_odb=proof['trial_odb'],new_wires=total,off_track=misplaced,approved=False)
    output.write_text(json.dumps(record,indent=2)+'\n')
    print('TRACK_CHECK',total,misplaced)


if __name__ == '__main__':
    track_check(*map(Path,sys.argv[1:]))
