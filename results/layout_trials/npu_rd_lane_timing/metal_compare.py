"""Check that only two named routes changed, then trace both extracted RC networks."""
import hashlib
import json
from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parent
out = root / 'measured'
sys.path.insert(0, str(root.parent / "weight_stage_ctl_repair"))
from parasitics import read_spef

targets = {'net13768', r'u_dp.r1\[298\]'}


def strip_routes(path):
    full, other = hashlib.sha256(), hashlib.sha256()
    selected = {}
    with path.open('rb') as f:
        for line in f:
            full.update(line)
            if line.startswith((b'    - net13768 ',br'    - u_dp.r1\[298\] ')):
                header = line.decode().strip()
                name = header.split()[1]
                assert name in targets and name not in selected and header.endswith(' + USE SIGNAL')
                other.update(line)
                route = b''
                for edge in f:
                    full.update(edge)
                    route += edge
                    if b';' in edge:
                        break
                assert route.strip().endswith(b';')
                selected[name] = dict(header=header, vias=len(re.findall(rb'\bVIA\d\d\b', route)),
                                      route=route.decode().strip())
            else:
                other.update(line)
    assert set(selected) == targets
    return full.hexdigest(), other.hexdigest(), selected


def compare(before, after):
    old_sha, old_remaining, old = strip_routes(before/'6_final.def')
    new_sha, new_remaining, new = strip_routes(after/'6_final.def')
    assert old_sha != new_sha and old_remaining == new_remaining
    assert old_sha == json.loads((out/'stream.json').read_text())['def_sha256']
    moved = {}
    for key in sorted(targets):
        assert old[key]['header'] == new[key]['header']
        assert new[key]['vias'] == 12
        moved[key] = dict(terminals=old[key]['header'], old_vias=old[key]['vias'], new_vias=new[key]['vias'],
                          trial_wire=new[key]['route'])
    proof = dict(original_def=old_sha, trial_def=new_sha, unchanged_def_content=old_remaining,
                 nets=moved, scope='Two-net OpenDB trial. Verification of connectivity in SPEF excludes GDS spacing and full layout checks.')
    if (after/'6_final.spef').exists():
        aliases = {net.replace('.', r'\.'):net for net in targets}
        a,b = [{aliases[k]:v for k,v in read_spef(d/'6_final.spef',set(aliases),'npu_rd_lane').items()}
               for d in (before, after)]
        for net in sorted(targets):
            assert a[net]['loads'] == b[net]['loads'] and len(b[net]['loads']) == 1
            assert a[net]['driver'] == b[net]['driver']
            moved[net].update(original_fF=a[net]['wire_fF'], trial_fF=b[net]['wire_fF'],
                              original_resistors=a[net]['resistors'], trial_resistors=b[net]['resistors'])
        with (after/'6_final.spef').open('rb') as f:
            proof['trial_spef'] = hashlib.file_digest(f,'sha256').hexdigest()
        (out / 'metal.json').write_text(json.dumps(proof,indent=2)+'\n')
    for key, value in moved.items():
        print(key, {k:v for k,v in value.items() if k not in ('terminals','trial_wire')})
    print('Identical apart from the two routes',old_remaining)


if __name__ == '__main__':
    compare(*map(Path,sys.argv[1:]))
