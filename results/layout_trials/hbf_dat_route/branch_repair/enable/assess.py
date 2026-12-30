"""Measure the follow-up against the 17-cell trial and verify both SRAM buses."""
from pathlib import Path
import sys
import json
from unittest.mock import patch
import csv
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
import measure
from compare_bus import parse_bus,timing,CORNERS


def check(work,ref,c):
    dest=work/'check'/c
    prior=ref/'check'/c
    a,x,left,w1,s1=timing.read(c,prior,True,json.loads((ref/'resources.json').read_text()))
    b,y,right,w2,s2=timing.read(c,dest,True,json.loads((work/'resources.json').read_text()))
    assert a.pop('check.tcl')!=b.pop('check.tcl') and a==b
    assert w1==w2 and not any('EST-0026' in w for w in w2)
    assert (dest/'check.tcl').read_bytes()==(prior/'check.tcl').read_bytes()+(here/'enable.tcl').read_bytes()
    text=(dest/'probe.log').read_text()
    bus=parse_bus(text,c)
    assert 'ENABLE_COMPLETE '+c in text
    e={'min':{},'max':{}}
    for line in text.splitlines():
        if not line.startswith('ENABLE_PATH '):continue
        _,co,mode,slack,src,tgt=line.split()
        assert co==c and src=='u_wr.dr_re$_DFF_PN0_/QN' and tgt not in e[mode]
        e[mode][tgt]=(float(slack),src)
    assert e['min'].keys()==e['max'].keys()
    for m in e:
        assert f'ENABLE_COUNT {c} {m} {len(e[m])}' in text
        for p in range(2):
            for q in range(4):assert f'u_wr.bank[{p}].u_data.m.col[{q}].u_ram/re' in e[m]
    result=dict(corner=c,baseline=x,modified=y,before_sha256=s1,trial_sha256=s2)
    with (dest/'endpoints.csv').open('w',newline='') as fp:
        writer=csv.writer(fp,lineterminator='\n')
        writer.writerow(['type','target','setup_ps','hold_ps'])
        for tag,data in [('address',bus),('enable',e)]:
            result[tag]={}
            for k,mode in [('setup','max'),('hold','min')]:
                val=min(v[0] for v in data[mode].values())
                failed=sum(v[0]<0 for v in data[mode].values())
                result[tag][k]=dict(worst=val,failed=failed,covered=len(data[mode]))
            for p in sorted(data['min']):writer.writerow([tag,p,data['max'][p][0],data['min'][p][0]])
    (dest/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(c,'setup',x['common_setup_ps'],y['common_setup_ps'],'hold',y['hold_ps'],'slew',y['slew_violations'],
          'address',result['address'],'enable',result['enable'])


def run(root,home,work,c,ref):
    assert c in CORNERS
    dest=work/'check'/c
    prior=ref/'check'/c
    model=json.loads((prior/(c+'.json')).read_text())
    tcl=(prior/'check.tcl').read_text()
    assert tcl==measure.probe.tcl('hbf_dat')+'\n'+(here.parent/'bus.tcl').read_text()
    program=tcl+(here/'enable.tcl').read_text()
    with patch.object(measure.probe,'tcl',return_value=program):
        measure.probe.run(root,home,model['run'],c,dest,guided=work/'apply'/'drive.odb')
    print('BUS_INPUT_OK',c)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    if sys.argv[1]=='run':run(*map(Path,sys.argv[2:5]),sys.argv[5],Path(sys.argv[6]))
    elif sys.argv[1]=='check':check(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4])
    else:raise ValueError('unknown step')
