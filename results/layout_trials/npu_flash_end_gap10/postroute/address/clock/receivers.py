"""Keep the paired branch plan and advance the two receiving register branches."""
from pathlib import Path
import json,sys
from select_pairs import select

def make(proof,sites,prior,dest):
    select(proof, prior)
    rows=prior.read_text().splitlines()
    assert len(rows)==28
    db={x['name']:x for x in json.loads(sites.read_text())}
    for name in ('cp_d_band1_75','cp_d_band2_112'):
        entry=db[name]
        assert entry['screenable'] and all(p['centre_hit'] for p in entry['pins'].values())
        assert entry['cell']=='HB4xp67_ASAP7_75t_R' and entry['replacement']=='BUFx4_ASAP7_75t_R'
        rows.append(' '.join(str(entry[t]) for t in ('name','cell','replacement','x','y')))
    assert len({r.split()[0] for r in rows})==30
    text='\n'.join(rows)+'\n'
    if dest.exists():assert dest.read_text()==text
    else:dest.write_text(text)
if __name__=='__main__':
    make(*map(Path,sys.argv[1:]))
