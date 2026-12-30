"""Replay the actual Tcl pin window plan and check the emitted LEF against each window."""
from pathlib import Path
import json, shutil, subprocess, sys, tempfile
from hashlib import file_digest

def digest(f):
    with f.open('rb') as s:return file_digest(s,'sha256').hexdigest()

def assess(flow,lef,dest):
    f=flow/'npu_hbm_end_pins.tcl'
    prefix,split,tail=f.read_text().partition('source /proj/flow/pins_window.tcl')
    assert split and tail.strip()=='joints_place'
    assert prefix.count('source /proj/flow/npu_edge_pins.tcl')==1
    assert prefix.count('/tmp/npu_hbm_end_pins.txt')==1
    dest.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp)
        (w/'pins').mkdir()
        plan=w/'pins/npu_hbm_end.txt'
        (w/'windows.tcl').write_text(prefix.replace('/proj/flow/','./').replace('/tmp/npu_hbm_end_pins.txt','pins/npu_hbm_end.txt'))
        for script in ['npu_edge_pins.tcl','pin_sides.py']:
            shutil.copyfile(flow/script,w/script)
        subprocess.run(['tclsh','windows.tcl'],cwd=w,check=True)
        windows=plan.read_text().splitlines()
        assert len(windows)==18 and all(row.split()[0] in ['top','bottom','left','right'] for row in windows)
        check=w/'checked.json'
        result=subprocess.run([sys.executable,'-B','pin_sides.py','npu_hbm_end',lef.resolve(),check],cwd=w)
        record=json.loads(check.read_text())
        assert record['plan']=='npu_hbm_end.txt' and record['pins']==10056
        assert record['width_um']==243.648 and record['height_um']==64.8
        assert sum(record['by_side'].values())==record['pins']
        assert result.returncode==0 and record['wrong']==0,record
        record['windows']=len(windows)
        record['digests']={p.name:digest(p) for p in [f,flow/'npu_edge_pins.tcl',flow/'pin_sides.py',plan,lef]}
        (dest/'pin_windows.json').write_text(json.dumps(record,indent=2)+'\n')
        shutil.copyfile(plan,dest/'pin_windows.txt')
if __name__=='__main__':
    assess(*map(Path,sys.argv[1:]))
