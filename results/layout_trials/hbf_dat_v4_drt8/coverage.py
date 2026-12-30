"""Verify the die coverage, input identity and overlap of a tiled router check."""
import json
import sys
from pathlib import Path
from collections import Counter
from verify import sha, marks
if not __debug__:
    raise RuntimeError('Assertions required')


def verify(root, key, n, dest):
    n = int(n)
    assert n > 1
    audit = json.loads((dest / (key+'.json')).read_text())
    boxes = []
    reports = []
    union = Counter()
    for i in range(n):
        directory = Path((root / f'{key}-slice-{n}-{i}.latest').read_text().strip())
        inputs = (directory / 'inputs.sha').read_text().splitlines()
        assert inputs[0].split()[0] == audit['trial_odb']
        assert inputs[1].split()[0] == sha(Path(__file__).with_name('slice.tcl'))
        assert inputs[2].split()[0] == audit['original_report']
        log = (directory / 'run.log').read_text().splitlines()
        assert log.count('DRC_END') == 1 and log[-1].startswith('finished 0 ')
        box, = [list(map(int, line.split()[1:])) for line in log if line.startswith('BOX_DBU ')]
        assert box == [0,max(0,803520*i//n-2000),209952,min(803520,803520*(i+1)//n+2000)]
        if boxes:
            assert boxes[-1][3] - box[1] == 4000
        boxes.append(box)
        path = directory / 'markers.rpt'
        hits = marks(path)
        reports.append(dict(sha256=sha(path),markers=hits.total(),log=sha(directory/'run.log')))
        union |= hits
    assert boxes[0][1] == 0 and boxes[-1][-1] == 803520
    record=dict(trial_odb=audit['trial_odb'],tool='OpenROAD drt::check_drc',boxes_nm=boxes,
                overlap_nm=4000, die_nm=[0,0,209952,803520], reports=reports,
                marker_count=union.total(),first_markers=list(union.elements())[:20],
                final_gds_drc=False,approved=False)
    (dest / f'{key}-coverage.json').write_text(json.dumps(record,indent=2)+'\n')
    print('TILED_CHECK_VERIFIED',n,union.total())


if __name__=='__main__':
    verify(Path(sys.argv[1]),sys.argv[2],sys.argv[3],Path(sys.argv[4]))
