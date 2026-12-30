"""Check the exact single-cell logical delta against all three unmodified ASAP7 Liberty views."""
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys


def signature(library,cell):
    text=library.split('\n  cell ('+cell+') {')
    assert len(text)==2
    body=text[1].split('\n  cell (')[0]
    assert not re.search(r'^\s*(ff|latch|statetable|three_state|ff_bank|latch_bank|bus|bundle|state_function)\s*[(:]',body,re.M)
    pins=re.findall(r'^    pin \((\S+)\) \{(.*?)^    \}',body,re.M|re.S)
    assert len(pins)==2 and {n for n,_ in pins}=={'A','Y'}
    ports={}
    for name,section in pins:
        direction,=re.findall(r'^\s*direction\s*:\s*(\w+);',section,re.M)
        func=re.findall(r'^\s*function\s*:\s*"([^"]+)";',section,re.M)
        powered=re.findall(r'^\s*power_down_function\s*:\s*"([^"]+)";',section,re.M)
        if name=='Y':
            assert direction=='output' and func==['A'] and powered==['(!VDD) + (VSS)']
        else:
            assert direction=='input' and not func and not powered
        ports[name]=dict(direction=direction,function=func,power_down=powered)
    return ports


def main(source, trial, lib_dir, measured):
    record=json.loads((measured/'physical.json').read_text())
    old,new=record['base_master'],record['trial_master']
    original,variant=source.read_bytes(),trial.read_bytes()
    assert record['logic']['original']==hashlib.sha256(original).hexdigest()
    assert record['logic']['trial']==hashlib.sha256(variant).hexdigest()
    inst=record['instance']
    assert original.count((old+' '+inst+' ').encode())==1
    assert original.replace((old+' '+inst+' ').encode(),(new+' '+inst+' ').encode())==variant
    checks={}
    for corner in ['TT','FF','SS']:
        path,=lib_dir.glob('*INVBUF_RVT_'+corner+'_nldm_220122.lib.gz')
        text=gzip.decompress(path.read_bytes()).decode()
        a,b=signature(text,old),signature(text,new)
        assert a==b
        checks[corner]=dict(model=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),pins=a)
    summary=dict(instance=inst,only_change=True,old=old,new=new,logic=record['logic'],corners=checks,
                 scope='Identity buffer function and pin check for the sole textual change. Does not cover delays or replace project equivalence tests.')
    (measured/'logic.json').write_text(json.dumps(summary,indent=2)+'\n')
    print('ONE_CELL_LOGIC',inst,old,new,list(checks.keys()),'Y=A')


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
