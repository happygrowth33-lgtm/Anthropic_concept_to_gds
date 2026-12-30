"""Prove the 12 local cuts for arbitrary two-state inputs with the actual corner Liberty cells."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys


def digest(p):
    with p.open('rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()


def generate(work,out):
    choices=json.loads((work/'choices.json').read_text())
    verified=json.loads((work/'resources.json').read_text())
    assert verified['saved']['exact_structural_delta']
    assert sum(len(v['chain']) for v in choices.values())==verified['removed']
    m=len(choices)
    v=[f'module compare(input [{m-1}:0] x, output mismatch);',f'  wire [{m-1}:0] pre;']
    for j,e in enumerate(choices.values()):
        prev=f'x[{j}]'
        for i,name in enumerate(e['chain']):
            assert re.fullmatch('hold[0-9]+',name)
            wire=f'n_{j}_{i}'
            v.extend([f'  wire {wire};',f'  BUFx2_ASAP7_75t_R {name} (.A({prev}), .Y({wire}));'])
            prev=wire
        v.append(f'  assign pre[{j}] = {prev};')
    v.extend(['  assign mismatch = |(pre ^ x);','endmodule',''])
    (out/'compare.v').write_text('\n'.join(v))
    return m,verified['removed']


def run(work,root,out):
    out.mkdir(exist_ok=True)
    count,removed=generate(work,out)
    base='/OpenROAD-flow-scripts'
    yy=base+'/tools/install/yosys/bin/yosys'
    summary={}
    for c in ('SS','FF','TT'):
        lib=base+'/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_INVBUF_RVT_'+c+'_nldm_220122.lib.gz'
        script='\n'.join(['read_liberty '+lib,'read_verilog compare.v','hierarchy -check -top compare',
                          f'select -assert-count {removed} compare/t:BUFx2_ASAP7_75t_R',
                          'select -clear','flatten','check -assert','sat -verify -prove mismatch 0 -show x -show mismatch',''])
        (out/(c+'.ys')).write_text(script)
        log=out/(c+'.log')
        with log.open('w') as fp:
            subprocess.run(['bwrap','--die-with-parent','--ro-bind',str(root),'/','--proc','/proc','--dev','/dev',
                            '--tmpfs','/tmp','--ro-bind',str(out),'/work','--chdir','/work','--clearenv',
                            '--setenv','PATH','/usr/bin:/bin',yy,'-Q','-s',c+'.ys'],stdout=fp,stderr=subprocess.STDOUT,check=True)
        assert 'SAT proof finished - no model found: SUCCESS!' in log.read_text()
        summary[c]=dict(independent_inputs=count,buffer_instances=removed,proof='SAT verified',lib=Path(lib).name,
            lib_sha256=digest(root/lib.lstrip('/')),yosys_sha256=digest(root/yy.lstrip('/')),output_sha256=digest(log))
        print('CUT_SAT_VERIFIED',c,count,removed)
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    run(*map(Path,sys.argv[1:]))
