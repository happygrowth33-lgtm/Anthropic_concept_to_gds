"""Add the separately verified control-tree replay to the five write-data experiments."""
from copy import deepcopy
from pathlib import Path
import csv,json,sys
from inputs import require
from collect import export
from page import build

def add(bus,out):
    d=Path(__file__).resolve().parent/'measured'
    require(bus/'drt-control/check.ok')
    compare=json.loads((d/'controls/comparison.json').read_text())
    info=json.loads((d/'timing.json').read_text())
    proof=json.loads((bus/'controls/proof.json').read_text())
    assert len(compare['checks'])==3 and info['latest']=='hold'
    assert proof['netlist']['other_changes']==0 and proof['netlist']['removed_instances']==10
    assert proof['cells']['before']==info['physical']['hold']['after']
    assert 'VALIDATED_CONTROLS 110 10 16 4' in (bus/'drt-control/check.log').read_text()
    export(bus/'drt-control/check.log',d/'controls/preflight.log')
    after={v['corner']:v for v in compare['checks']}
    combined=[]
    for row in info['checks']:
        combined.append(row)
        if row['variant']!='hold':continue
        c=row['corner'];w=after[c]
        new=deepcopy(row)
        new['variant']='controls'
        b=new['block']
        # Every exported numeric block metric must come from its own replay.
        actual=w['after']
        for k in ('common_setup_ps','own_setup_ps','hold_ps','slew','cap','fanout'):
            assert b[k]==w['before'][k]
        new['block']=dict(actual)
        combined.append(new)
    assert len(combined)==18
    info['checks']=combined
    info['latest']='controls'
    desc=info['physical']['controls']=deepcopy(info['physical']['hold'])
    desc.update(after=proof['cells']['after'],control_buffers=10,total_removed=4311,control_endpoints=34)
    assert desc['before']-desc['after']==desc['total_removed']
    info['scope']+=' On the final variant 10 further buffers are removed from f_v. The affected count and guide lengths in physical refer to f_d only.'
    (d/'combined.json').write_text(json.dumps(info,indent=2)+'\n')
    with (d/'NPU-edge-A-timing-KO.csv').open(encoding='utf-8-sig') as f:table=list(csv.reader(f))
    output=[table[0]]
    for row in table[1:]:
        output.append(row)
        if row[1]!='홀드 여유 보완':continue
        w=after[row[2]]['after']
        add=row[:]
        add[1]='제어 경로 포함'
        add[4:12]=[w[k] for k in ('common_setup_ps','total_negative_setup_ps','own_setup_ps','hold_ps','total_negative_hold_ps','slew','cap','fanout')]
        add[19]=4311
        output.append(add)
    assert len(output)==19 and all(len(row)==len(table[0]) for row in output)
    with (out/'NPU-edge-A-timing-KO.csv').open('w',encoding='utf-8-sig',newline='') as f:
        csv.writer(f,lineterminator='\n').writerows(output)
    export(out/'NPU-edge-A-timing-KO.csv',d/'controls/combined-KO.csv')
    build(out,combined=True)
if __name__=='__main__':add(*map(Path,sys.argv[1:]))
