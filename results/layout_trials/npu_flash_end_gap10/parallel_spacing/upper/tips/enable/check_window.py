"""Run the unmodified project window checks around four resized buffers."""
import hashlib
import json
from pathlib import Path
import sys

import drc_asap7 as deck

if not __debug__:
    raise RuntimeError('Assertions required')

# Cores in nm, each with the standard 2 um margin on every side.
cores = [(583000,1255000,587000,1258500), (578000,1267000,582000,1271000),
         (570500,1279500,574500,1283000)]


def run(gds,dest):
    deck.start(str(gds))
    assert deck.DBU == .00025 and deck.MARGIN == 2
    assert deck.mdrc.E.gds_top() == b'npu_flash_end'
    assert not deck.PLACES
    checks = []
    with gds.open('rb') as f:
        sha = hashlib.file_digest(f, 'sha256').hexdigest()
    for i,box in enumerate(cores):
        x,y,u,v=box
        assert x>=570000 and y>=1254000 and u<=587000 and v<=1284000
        found,names,area,inside = deck.window(tuple(v*4 for v in box))
        assert not inside and sum(area) > 0
        keys=sorted(k for k in names if not k.startswith('ACTIVE.LUP'))
        assert len(keys)>200
        print('CORE',i,'window rules',len(keys),'markers',len(found),flush=True)
        checks.append(dict(core_nm=box,area_dbu2=area,markers=found,rules=keys))
    payload=dict(sha256=sha,units_nm=0.25,halo_nm=2000,latchup=False,global_drc=False,windows=checks)
    dest.write_text(json.dumps(payload,indent=1)+'\n')
    print('LOCAL_COMPLETE',len(cores),sum(len(k['markers']) for k in checks))


if __name__ == '__main__':
    run(*map(Path,sys.argv[1:]))
