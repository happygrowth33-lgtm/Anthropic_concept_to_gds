"""Verify the selected OpenDB checkpoint against the TT sweep and a fresh DB read."""
from pathlib import Path
import hashlib
import json
import re
import sys


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def verify(odb):
    trial = Path(__file__).resolve().parent
    saved = trial / 'selected'
    sweep = json.loads((trial / 'lane_sweep.json').read_text())
    data = sweep['trials']
    assert len(data) == len({r['trial'] for r in data}) == 11
    baseline, r2 = data[:2]
    assert baseline['trial'] == 'original' and r2['trial'] == 'r2'
    candidates = [r for r in data[1:] if r['hold_ps'] >= 20 and r['tns_ps'] >= r2['tns_ps']]
    best = max(candidates, key=lambda r: (r['setup_ps'], r['tns_ps'], -r['extra_buffers']))
    assert best['trial'] == 'fine-b24' and best['extra_buffers'] == 4

    sta = (saved / 'r2.log').read_text()
    read = (saved / 'reopen.log').read_text()
    for log in (sta, read):
        assert 'finished 0 peak' in log and '[ERROR' not in log
    assert 'END_STA_COMPLETE r2' in sta and 'CLOCK_SAVED' in sta
    assert 'FLASH_SITES_OK 4 38286' in sta
    assert 'FLASH_REOPENED 4 38290' in read
    extra = re.findall(r'^FLASH_DELAY (.+)', sta, re.M)
    assert len(extra) == 4 and extra == sweep['added'][best['trial']]
    buffers = re.findall(r'^CHECKED_BUFFER (.+)', read, re.M)
    assert buffers == [' '.join(row.split()[1:6]) for row in extra]
    assert re.findall(r'^CHECKED_END (.+)', read, re.M) == ['0 cp_d_lane0_136', '3 cp_d_lane3_153']
    fields = {'worst slack max': 'setup_ps', 'worst slack min': 'hold_ps', 'tns max': 'tns_ps'}
    for label, field in fields.items():
        assert float(re.search('^' + label + r' (-?[\d.]+)$', sta, re.M)[1]) == best[field]
    assert 'tns min 0.0000' in sta
    first = sta.split('END_GROUP whole max\n')[1].split('END_GROUP ')[0]
    assert 'u_link/r_valid[2]' in first and 'u_rd.lane[2].u_lane/r_valid' in first
    passes = (saved / 'place.log').exists()
    if passes:
        place = (saved / 'place.log').read_text()
        assert 'FLASH_PLACEMENT_OK' in place and 'finished 0 peak' in place and '[ERROR' not in place
        assert buffers == re.findall('^CHECKED_BUFFER (.+)', place, re.M)
    result = dict(best, scope=sweep['scope'], odb_sha256=sha(odb), instances=38290,
                  check_placement=passes, reopened_buffers=buffers,
                  delta_setup_ps=round(best['setup_ps']-r2['setup_ps'], 4),
                  delta_tns_ps=round(best['tns_ps']-r2['tns_ps'], 4),
                  critical_path='u_link/r_valid[2] to u_rd.lane[2].u_lane/r_valid',
                  additional_checks={f.name: sha(f) for f in sorted(saved.glob('*.log'))})
    dest = saved / 'selected.json'
    if dest.exists():
        assert result == json.loads(dest.read_text()), 'saved checkpoint or analysis changed'
    else:
        dest.write_text(json.dumps(result, indent=2) + '\n')
    print(result['trial'], result['setup_ps'], result['hold_ps'], result['check_placement'])


if __name__ == '__main__':
    verify(Path(sys.argv[1]))
