"""Verify the three archived GRT trials against their matching pre-resize samples."""
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

from assess import report, sep

if not __debug__:
    raise RuntimeError('Use Python without -O')

here = Path(__file__).resolve().parent
src = here / 'measured'
prior = here.parent / 'measured/checked.json'


def load(p):
    return json.loads(p.read_text())


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def physical():
    state = load(src / 'checked.json')
    parent = load(prior)
    assert state['parent_odb_sha256'] == parent['trial_odb_sha256']
    assert state['guides_sha256'] == parent['validation']['trial_guide_sha256']
    assert state['placement'] and state['unchanged_guides'] and state['pin_count'] == 4
    names = {'place21200': 1, 'place21218': 3}
    assert state['edits'] == {k: ['BUFx3', 'BUFx6f'] for k in names}
    coords = load(src / 'pin_check.json')
    reopened = (src / 'reopen.log').read_text()
    assert 'DRIVE_PLACEMENT_OK 2' in reopened and 'finished 0 peak' in reopened
    rows = [row.split('\t') for row in (src / 'changes.tsv').read_text().splitlines()]
    assert len(rows) == 2 and {r[0] for r in rows} == names.keys()
    for name, old, new, x, y, dx, width, orient, length, loads, dy, dest in rows:
        site = coords[name]
        assert [old, new] == state['edits'][name] and site['bit'] == names[name]
        assert [int(y), int(dy), orient, dest] == [site[k] for k in ('old_y', 'new_y', 'old_o', 'new_o')]
        assert set(site['pins']) == {'A', 'Y'}
        assert int(dx) % 54 == int(dy) % 270 == 0 and width == '540' and loads == '1'
        for port, pin in site['pins'].items():
            a, b, c, d = pin['guide']
            xx, yy = pin['restored_pin_nm']
            assert int(dx) <= xx < int(dx) + int(width) and int(dy) <= yy < int(dy) + 270
            assert min(xx - a, yy - b, c - xx, d - yy) == pin['edge_margin_nm'] > 0
            assert reopened.count(f"DRIVE_PIN {name} {port} {pin['net']} {xx} {yy}\n") == 1
    proof = load(src / 'sat/summary.json')
    assert set(proof) == set(state['boolean_proofs']) == {'SS','TT','FF'}
    for co, result in proof.items():
        path = src / 'sat' / (co + '.log')
        assert result['log_sha256'] == digest(path)
        assert 'SAT proof finished - no model found: SUCCESS!' in path.read_text()
        assert result['inputs'] == result['changes'] == 2
    return {site['endpoint'] for site in coords.values()}


def comparisons(ref, tmp, co, targets):
    report(ref, tmp, co)
    m = load(src / co / 'result.json')
    assert load(tmp / co / 'result.json') == m
    text = [(p / 'probe.log').read_text() for p in (ref, src / co)]
    assert [digest(p / 'probe.log') for p in (ref, src / co)] == [m['old_sha256'], m['new_sha256']]
    for t in text:
        assert 'EST-0026' not in t and '[ERROR' not in t and 'stopping only this trial' not in t
        assert t.count('finished 0 peak') == t.count('CROSS_COMPLETE ' + co) == 1
    detours = [[s for s in t.splitlines() if s.startswith('CROSS_PATH ')] for t in text]
    assert detours[0] == detours[1] and len(detours[1]) == 4
    assert all(float(s.split()[4]) > 0 for s in detours[1])
    keys = ('common_setup_ps','hold_ps','slew_violations','cap_violations','fanout_violations')
    assert all(m['before'][k] == m['after'][k] for k in keys)
    assert all(m['after'][k] == 0 for k in keys[2:])
    assert m['after']['common_setup_tns'] >= m['before']['common_setup_tns']
    assert all(x['worst'] > 0 and x['failed'] == 0 for x in m['limits'].values())
    assert all(set(v) == (targets if k.startswith('BUS_') else set()) for k,v in m['changed'].items())
    before, after = (sep(t, co) for t in text)
    assert set(m['pins']) == targets
    for tag, mode in sorted(before):
        group = before[tag, mode]
        new = after[tag, mode]
        for pin in sorted(group):
            a, start = group[pin]
            b, same = new[pin]
            assert start == same and b > 0
            if pin in targets:
                assert (a < 0) == (co == 'SS' and mode == 'max')
                if mode == 'max':
                    assert b > a
            else:
                assert a == b
            yield (co, '주소' if tag == 'BUS' else '읽기 허용', '셋업' if mode == 'max' else '홀드',
                   start, pin, a, b, round(b - a, 6))


def verify(work, path):
    targets = physical()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / 'replay'
        shutil.copytree(src, tmp)
        rows = [row for c in ['SS','TT','FF'] for row in comparisons(work / ('cross-' + c), tmp, c, targets)]
    assert len(rows) == 582 and sum(r[-1] != 0 for r in rows) == 12
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['코너','구분','검사','출발점','도착점','변경 전 여유(ps)','변경 후 여유(ps)','변화(ps)'])
        writer.writerows(sorted(rows, key=lambda r: (r[-1] == 0, r[5])))
    print('Verified local SAT at 3 corners, 4 pins, 12 detour checks and all 582 SRAM checks.')


if __name__ == '__main__':
    verify(Path(sys.argv[1]), Path(sys.argv[2]))
