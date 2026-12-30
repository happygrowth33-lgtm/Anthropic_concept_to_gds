"""Timing screen relative to the same postroute parasitics as the one-cell experiment."""
import sys
import json
import re
import hashlib
from pathlib import Path


def measure(data, source):
    text=(data/'run.log').read_text()
    assert text.count('DRIVE_EDIT ')==1 and text.count('DRIVE_PLACED')==1
    assert 'DRIVE_EDIT wire32254 BUFx16f_ASAP7_75t_R BUFx12f_ASAP7_75t_R 103302 140670' in text
    assert text.count('TIMING_TT_END')==1 and text.count('SWAP_VERIFIED')==1
    before=json.loads((source/'hold/measured/one.json').read_text())
    stamp={Path(path).name:h for h,path in (line.split('  ',1) for line in (data/'inputs.sha').read_text().splitlines())}
    for file,h in stamp.items():
        if file in ('eval.tcl','smaller.tcl'):
            continue
        assert h==before['files'][file]
    assert 'Found 805 unannotated drivers.' in text
    assert 'Found 0 partially unannotated drivers.' in text
    metrics={}
    for name,key in [('worst slack max','setup_ps'),('worst slack min','hold_ps'),('tns max','tns_max_ps')]:
        value,=re.findall('^'+name+r' ([-.\d]+)$',text,re.M)
        metrics[key]=float(value)
    original=before['trial']
    delta={k:round(metrics[k]-original[k],4) for k in metrics}
    result=dict(corner='TT',period_ps=1000,approved=False,before=original,trial=metrics,delta=delta,
                changes=re.findall('^DRIVE_EDIT (.*)$',text,re.M),inputs=stamp,
                log=hashlib.sha256(text.encode()).hexdigest(),placement=True,
                scope='One smaller driver compared to the one-cell trial. Same extracted wire parasitics. Static timing screen without a new extraction or GDS.')
    (source/'setup/measured/smaller.json').write_text(json.dumps(result,indent=2)+'\n')
    print('DRIVE',metrics,delta)


if __name__=='__main__':
    measure(*map(Path,sys.argv[1:]))
