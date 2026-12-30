"""Verify the complete regenerated Verilog, exact guide identity, and corner logic."""
from pathlib import Path
import itertools
import json
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from equivalence import digest


def changes(where):
    edits={}
    for row in (where/'changes.tsv').read_text().splitlines():
        name,k,new,*rest=row.split('\t')
        assert name not in edits
        edits[name]=(k,new)
    assert len(edits)==(17 if (where/'missing.log').is_file() else 19)
    return edits


def sat(root,loc,edits):
    here=loc/'sat'
    here.mkdir(exist_ok=True)
    wires=[]
    offset=0
    for j,(name,(a,b)) in enumerate(edits.items()):
        assert (a.startswith('BUF') and b.startswith('BUF')) or (a,b)==('OR4x1','OR4x2')
        ports='A' if a.startswith('BUF') else 'ABCD'
        conns=', '.join('.%s(x[%d])'%(p,offset+i) for i,p in enumerate(ports))
        offset+=len(ports)
        for kind,label in [(a,'src'),(b,'dst')]:
            wires.append(f'  {kind}_ASAP7_75t_R {label}_{name} ({conns}, .Y({label}[{j}]));')
    count=len(edits)
    code=[f'module compare(input [{offset-1}:0] x, output mismatch);', f'  wire [{count-1}:0] src, dst;']
    (here/'compare.v').write_text('\n'.join(code+wires+['  assign mismatch = |(src ^ dst);','endmodule','']))
    base='/OpenROAD-flow-scripts'
    yy=base+'/tools/install/yosys/bin/yosys'
    results={}
    for c in ['SS','TT','FF']:
        head=base+'/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_'
        lib=[head+'INVBUF_RVT_'+c+'_nldm_220122.lib.gz',head+'SIMPLE_RVT_'+c+'_nldm_211120.lib.gz']
        script='\n'.join(['read_liberty '+s for s in lib]+['read_verilog compare.v','hierarchy -check -top compare',
                'flatten','check -assert','sat -verify -prove mismatch 0 -show x -show mismatch',''])
        (here/(c+'.ys')).write_text(script)
        log=here/(c+'.log')
        with log.open('w') as fp:
            subprocess.run(['bwrap','--die-with-parent','--ro-bind',str(root),'/','--proc','/proc','--dev','/dev',
                            '--tmpfs','/tmp','--ro-bind',str(here),'/work','--chdir','/work','--clearenv',
                            '--setenv','PATH','/usr/bin:/bin',yy,'-Q','-s',c+'.ys'],stdout=fp,stderr=subprocess.STDOUT,check=True)
        assert 'SAT proof finished - no model found: SUCCESS!' in log.read_text()
        results[c]=dict(inputs=offset,changes=count,proof='SAT verified',log_sha256=digest(log),
                        libraries={Path(s).name:digest(root/s.lstrip('/')) for s in lib})
        print('DRIVE_SAT_VERIFIED',c,offset,count)
    (here/'summary.json').write_text(json.dumps(results,indent=2)+'\n')


def validate(parent,loc,root):
    edits=changes(loc)
    physical=loc/'apply'
    before=json.loads((parent/'resources.json').read_text())
    assert digest(physical/'drive.guide')==before['saved']['trial_guide_sha256']
    assert digest(parent/'physical'/'after.v')==before['saved']['verilog_sha256']
    count=set()
    with (parent/'physical'/'after.v').open() as a,(physical/'drive.v').open() as b:
        for i,(p,q) in enumerate(itertools.zip_longest(a,b,fillvalue='')):
            if p==q:continue
            name=p.split()[1]
            old,new=edits[name]
            assert name not in count and p.startswith(' '+old+'_ASAP7_75t_R ')
            assert p.replace(' '+old+'_',' '+new+'_',1)==q,(i,p,q)
            count.add(name)
    assert count==edits.keys()
    log=(physical/'run.log').read_text()
    pins={}
    for line in (loc/'pins.tsv').read_text().splitlines():
        n,p,k,*_=line.split()
        if n in edits:pins[n,p]=k
    checked=len(pins)
    for line in log.splitlines():
        if not line.startswith('DRIVE_PIN '):continue
        _,n,p,k,x,y=line.split()
        assert pins.pop((n,p))==k
    assert not pins and f'DRIVE_PLACEMENT_OK {len(edits)}' in log and 'finished 0 peak' in log and '[ERROR' not in log
    sat(root,loc,edits)
    data={k:before[k] for k in ['baseline_odb_sha256','prior_odb_sha256']}
    data.update(parent_odb_sha256=before['trial_odb_sha256'],trial_odb_sha256=digest(physical/'drive.odb'),
                earlier_buffers_removed=before['removed'],cell_changes=len(count),matched_pins=checked,
                identical_guides=True,verified_logic=['SS','TT','FF'],scope='GRT only. Detailed route and extraction pending.',
                saved=dict(placement_checked=True,verilog_sha256=digest(physical/'drive.v'),
                   original_guide_sha256=before['saved']['original_guide_sha256'],
                   trial_guide_sha256=digest(physical/'drive.guide')))
    (loc/'resources.json').write_text(json.dumps(data,indent=2)+'\n')
    print('DRIVE_VERIFY',len(count),checked)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    validate(*map(Path,sys.argv[1:]))
