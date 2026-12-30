"""Report post-route cell screening with the same extracted wires and constraints."""
from pathlib import Path
import hashlib
import json
import re
import sys


def measure(trial, ref, dest):
    base = json.loads((ref/'seventh-tt.json').read_text())
    files = {Path(path).name:h for h,path in (line.split('  ',1) for line in (trial/'inputs.sha').read_text().splitlines())}
    assert files['measured.spef'] == base['files']['measured.spef']
    assert files['changed.odb'] == base['db']
    assert sum(k.endswith('.blib') for k in files) == 24
    data = (trial/'run.log').read_text()
    assert 'SWAP_VERIFIED hold40648 BUFx2_ASAP7_75t_R HB2xp67_ASAP7_75t_R 37962 86670 MX' in data
    assert data.count('TIMING_TT_END') == 1 and data.count('HOLD_CHECK') == 1
    results = {}
    for prefix,key in [('worst slack max','setup_ps'), ('worst slack min','hold_ps'), ('tns max','tns_max_ps')]:
        parsed = re.findall(r'^'+prefix+r' ([-.\d]+)$',data,re.M)
        assert len(parsed)==1, (key, parsed)
        results[key] = float(parsed[0])
    assert f"Found {base['unannotated']} unannotated drivers." in data
    assert 'Found 0 partially unannotated drivers.' in data
    detail = data.split('HOLD_CHECK')[1]
    assert 'hold40648/Y (HB2xp67_ASAP7_75t_R)' in detail and 'u_wr.u_flist.m.col[0].u_ram' in detail
    nets = []
    for path in detail.split('Startpoint: ')[1:]:
        if 'hold40648/Y' not in path:
            continue
        delay = re.search(r'Path Type: (\S+)',path)[1]
        slack = float(re.search(r'([-\d.]+)\s+slack \((?:MET|VIOLATED)\)',path)[1])
        nets.append(dict(kind=delay,startpoint=path.splitlines()[0],endpoint=re.search('Endpoint: (.*)',path)[1],slack_ps=slack))
    assert len(nets)>=2 and {'max','min'}=={n['kind'] for n in nets}
    report = dict(period_ps=1000, corner='TT', unannotated=base['unannotated'], source={k:base[k] for k in results},
                  trial=results, delta={k:round(v-base[k],4) for k,v in results.items()}, paths=nets,
                  instance='hold40648', old='BUFx2_ASAP7_75t_R', new='HB2xp67_ASAP7_75t_R',
                  files={**files, 'run.log':hashlib.sha256(data.encode()).hexdigest()}, placement_check=True,
                  scope='In-memory replacement reusing extracted wire RC. Trial only. Not applied to the distributed stream.',
                  approved=False)
    (dest/'one.json').write_text(json.dumps(report,indent=2)+'\n')
    print('HOLD_SCREEN',results,report['delta'])


if __name__ == '__main__':
    measure(*map(Path,sys.argv[1:]))
