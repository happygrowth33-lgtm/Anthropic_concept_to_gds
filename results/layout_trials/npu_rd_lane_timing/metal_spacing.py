"""Move one M6 run by two tracks to clear the wide VSS stripe."""
from collections import Counter
from pathlib import Path
import sys
import json
from metal_paths import parts, strip_routes, sha, targets


def main(original, native, trial, mode):
    control = json.loads((native/'comparison.json').read_text())
    assert sha(original/'6_final.odb') == control['source_odb_sha256']
    assert sha(native/'6_final.def') == control['native_def_sha256']
    assert sha(native/'paths.tsv') == control['native_plan_sha256']
    records = (native/'paths.tsv').read_text().splitlines()
    assert len(records)==46
    edits = [s for s in records if '429520' in s]
    assert len(edits)==5 and all(s.split('\t')[0]=='net13768' for s in edits)
    assert (429392-16)%64==0 and 429580-429392-16==172
    updated = [s.replace('429520','429392') for s in records]
    plan = trial/'paths.tsv'
    text = '\n'.join(updated)+'\n'
    if mode=='plan':
        if not plan.is_file():
            plan.write_text(text)
        assert text==plan.read_text()
        return
    assert mode=='check' and text==plan.read_text()
    h,rest,wires = strip_routes(trial/'6_final.def')
    assert rest==control['other_def_sha256'] and h!=control['native_def_sha256']
    boxes = {}
    for n in sorted(targets):
        expected = [s for s in updated if s.split('\t')[0]==n]
        items = list(parts(wires[n]['route']))
        assert Counter('\t'.join(map(str,(n,*s))) for s in items)==Counter(expected)
        assert sum(row[3]=='via' for row in items)==12
        if n=='net13768':
            assert ('M6',1360,429392,'wire',4188,429392) in items
            assert ('M5',4188,429392,'wire',4188,429708) in items
            assert ('M7',1360,331280,'wire',1360,429392) in items
        else:
            assert [list(i) for i in items]==control['paths'][n]
        boxes[n] = items
    result = dict(previous_native_def=control['native_def_sha256'], original_def=control['source_def_sha256'],
                  unchanged_def_content=rest, trial_def=h, odb_sha256=sha(trial/'6_final.odb'),
                  paths=boxes, net='net13768', m6_y_nm=[429520,429392], m6_ground_clearance_nm=[44,172],
                  scope="Two tracks on M6. The M7 run is 128 nm shorter and M5 is 128 nm longer. The data net is unchanged.")
    (trial/'comparison.json').write_text(json.dumps(result,indent=2)+'\n')
    print("M6 change verified",rest[:12],result['m6_ground_clearance_nm'])


if __name__=='__main__':
    main(*map(Path,sys.argv[1:4]),sys.argv[4])
