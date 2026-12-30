"""List common launch paths on all 11 bits plus the long leg on bit 1."""
from pathlib import Path
import json
import sys


def candidates(cone):
    before={}
    for j in range(11):
        root=cone[str(j)]
        stages=root['common']
        i=next(k for k, (_,cell,*_) in enumerate(stages) if cell.startswith('INV'))
        chain=stages[:i]
        assert 6<=len(chain)<=13 and all(inst.startswith('hold') and master=='BUFx2_ASAP7_75t_R'
                                        for inst, master, *rest in chain)
        assert stages[i][1]=='INVx4_ASAP7_75t_R'
        before[str(j)]=dict(launch=root['source'],pin='QN',start=root['source_net'],
                sink=stages[i][0],chain=[s[0] for s in chain],outputs=[s[-1] for s in chain])
    # Preserve the first repeater on the long leg of bit 1 and the branching cell.
    steps=cone['1']['paths']['u_wr.bank[1].u_data.m.col[3].u_ram']
    assert [s[0] for s in steps[8:13]]==['hold40248','hold37773','hold40249','hold37425','hold37774']
    assert all(s[1]=='BUFx2_ASAP7_75t_R' for s in steps[8:13])
    before['1b']=dict(launch='hold40248',pin='Y',start='net40248',sink='hold37425',
                       chain=['hold37773','hold40249'],outputs=['net37773','net40249'])
    return before


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    here=Path(sys.argv[1])
    v=candidates(json.loads((here/'cone.json').read_text()))
    (here/'choices.json').write_text(json.dumps(v,indent=2)+'\n')
    keys=[k for item in v.values() for k in [item['start']]+item['outputs']]
    assert len(keys)==len(set(keys))
    (here/'nets.txt').write_text('\n'.join(sorted(keys))+'\n')
    print(len(v),len(keys))
