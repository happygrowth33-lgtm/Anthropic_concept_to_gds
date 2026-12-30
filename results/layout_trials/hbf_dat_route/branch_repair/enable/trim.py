"""Retain the last two enable buffers to keep the splice in different global cells."""
import json
import sys
from pathlib import Path


def trim(loc):
    data=json.loads((loc/'initial.json').read_text())
    enable=data['re']
    assert len(enable['chain'])==11 and enable['chain'][-2:]==['hold37496','hold40236']
    enable['sink']=enable['chain'][-2]
    for k in ['chain','outputs']:enable[k]=enable[k][:-2]
    (loc/'choices.json').write_text(json.dumps(data,indent=2)+'\n')


if __name__=='__main__':
    if not __debug__:raise ValueError('enable assertions')
    trim(Path(sys.argv[1]))
