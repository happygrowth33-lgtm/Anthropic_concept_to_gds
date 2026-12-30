"""Draft an independent follow-up from the proven 73-net DB with two additional cuts."""
from pathlib import Path
import json
import sys


def augment(base,output):
    data=json.loads((base/'choices.json').read_text())
    added=['40231','38483','40232','37495','40233','38484','40234','37434','40235','37496','40236']
    data['re']=dict(launch='u_wr.dr_re$_DFF_PN0_',pin='QN',start='_013447_',sink='_098543_',
                   chain=['hold'+v for v in added],outputs=['net'+v for v in added])
    data['3b']=dict(launch='hold40278',pin='Y',start='net40278',sink='hold37438',
                    chain=['hold37744','hold40279'],outputs=['net37744','net40279'])
    assert len(data)==14
    keys=[net for v in data.values() for net in [v['start']]+v['outputs']]
    assert len(keys)==len(set(keys))==109
    (output/'choices.json').write_text(json.dumps(data,indent=2)+'\n')
    (output/'nets.txt').write_text('\n'.join(sorted(keys))+'\n')


if __name__=='__main__':
    if not __debug__:raise ValueError('enable assertions')
    augment(*map(Path,sys.argv[1:]))
