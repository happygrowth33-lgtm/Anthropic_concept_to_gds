"""Compare the first FastRoute result with the two R2 experiments at the same stage.

The 12f rerun writes an independent pre-repair checkpoint, which is audited
even when repair or detailed routing is pending. No signoff files are created.
"""
from pathlib import Path
import csv
import hashlib
import json
import gzip
import re
import sys

here=Path(__file__).resolve().parent
out=here/'selected/drive/global'
def sha(p):
    # The original global-route snapshots can be archived after detailed route.
    # Always verify the uncompressed bytes against the original manifests.
    if p.suffix == '.odb' and not p.exists() and p.with_suffix('.odb.zst').is_file():
        import subprocess
        with subprocess.Popen(['zstd', '-qdc', p.with_suffix('.odb.zst')], stdout=subprocess.PIPE) as proc:
            digest = hashlib.file_digest(proc.stdout, 'sha256').hexdigest()
            if proc.wait():
                raise ValueError(f'Cannot read the archived database {p}')
            return digest
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def route(raw):
    cmd=re.search(r'^global_route -congestion_report_file .*$',raw,re.M)[0]
    head=raw.index(cmd)
    end=re.search(r'^\[INFO GRT-0014\] Routed nets: (\d+)$',raw[head:],re.M)
    sample=raw[head:head+end.end()]
    lengths=int(re.search(r'Total wirelength: (\d+) um',sample)[1])
    vias=int(re.search(r'Final number of vias: (\d+)',sample)[1])
    table=sample.split('Final congestion report:\n')[-1]
    values=re.findall(r'^(M[1-7]|Total)\s+(\d+)\s+(\d+)\s+[\d.]+%\s+\d+\s+/\s*\d+\s*/\s*(\d+)$',table,re.M)
    info={l:dict(capacity=int(c),demand=int(d),overflow=int(v)) for l,c,d,v in values}
    assert len(info)==8
    for k in ['capacity','demand','overflow']:
        assert sum(v[k] for l,v in info.items() if l!='Total')==info['Total'][k]
    return dict(command=cmd,active_nets=int(end[1]),wire_um=lengths,vias=vias,layer=info),sample+'\n'

def guides(path):
    seen=set()
    entries=0
    layers={}
    with path.open() as f:
        for name in f:
            net=name.rstrip()
            assert net and net not in seen and next(f).strip()=='('
            seen.add(net)
            n=0
            for line in f:
                if line.strip()==')':
                    break
                x,y,u,v,l=line.split()
                assert 0<=int(x)<int(u)<=649728 and 0<=int(y)<int(v)<=1346544 and l in ['M'+str(k) for k in range(1,8)]
                layers[l]=layers.get(l,0)+1
                n+=1
            else:raise ValueError(net)
            assert n
            entries+=n
    return dict(nets=len(seen),boxes=entries,layers=layers,guide_hash=sha(path))

def comparison(old,first,second):
    out.mkdir(exist_ok=True,parents=True)
    contents=[p.read_text() for p in [old/'flow.log',first/'grt.log',second/'grt.log']]
    extracts=[route(s) for s in contents]
    b,a,r=[z[0] for z in extracts]
    assert b['command']==a['command'] and a==r
    assert b['layer']['Total']['overflow']==53203 and r['layer']['Total']['overflow']==0
    assert 'GRT-0116' in contents[0] and 'stopping only this trial' in contents[1]
    inputs=json.loads((first/'inputs.json').read_text())
    assert inputs==json.loads((second/'inputs.json').read_text())==json.loads((out.parent/'global_inputs.json').read_text())['inputs']
    work=second/'work'
    loc=work/'results/asap7/npu_flash_end/base'
    for file in ('4_cts.odb','4_cts.sdc'):
        assert sha(loc/file)==inputs[file]
    for key,(_,sample) in zip(['baseline','first','repeat'],extracts):
        (out/(key+'.log.gz')).write_bytes(gzip.compress(sample.encode(),mtime=0))
    lines=contents[-1].split('FLASH_BEFORE_REPAIR ')[1].split('FLASH_BEFORE_DONE')[0]
    assert lines.startswith('38290\n') and 'FLASH_BEFORE_DONE' in contents[-1]
    pre={key:float(re.search('^'+key+r' ([-\d.]+)$',lines,re.M)[1]) for key in ['worst slack max','worst slack min','tns max','tns min']}
    reports=guides(work/'before.guide')
    assert reports['nets']==r['active_nets']
    summary=dict(scope='Before incremental repair only. Original 1.344 um gap vs 9.984 um with resized drivers and R2. '
                 'Same FastRoute command, different parent checkpoint and different number of nets.',
                 baseline=b,repeat=r,reproduced_first=True,checkpoint_guide=reports,pre_repair_ps=pre,
                 before={fn:sha(work/fn) for fn in ('before.odb','before.sdc','before.guide')})
    phase='recovery checkpoint'
    if (second/'grt.ok').is_file():
        for line in (second/'grt.ok').read_text().splitlines():
            h,file=line.split('  ',1)
            assert sha(Path(file))==h
        assert 'finished 0 peak' in contents[-1] and '[ERROR' not in contents[-1]
        report=work/'reports/asap7/npu_flash_end/base/5_global_route.rpt'
        raw=report.read_text()
        (out/'5_global_route.rpt.gz').write_bytes(gzip.compress(report.read_bytes(),mtime=0))
        timing={k:float(re.search('^'+k+r' ([-\d.]+)$',raw,re.M)[1]) for k in ['worst slack max','max slew violation count','hold violation count','setup violation count']}
        mins=[float(v) for k,v in re.findall(r'Path Type: (min|max).*?\n\s*([-\d.]+)\s+slack \((?:MET|VIOLATED)\)',raw,re.S) if k=='min']
        assert mins
        timing['worst slack min']=min(mins)
        phase='completed global route'
        summary.update(after={fn:sha(loc/fn) for fn in ('5_1_grt.odb','5_1_grt.sdc','route.guide')},
                       after_guides=guides(loc/'route.guide'),after_timing=timing)
    summary['phase']=phase
    (out/'comparison.json').write_text(json.dumps(summary,indent=2)+'\n')
    with (out/'layers.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['layer','original_overflow','new_overflow','original_demand','new_demand'])
        for key in b['layer']:
            l=b['layer'][key];m=r['layer'][key]
            w.writerow([key,l['overflow'],m['overflow'],l['demand'],m['demand']])
    print(phase,reports['nets'],pre,summary.get('after_timing'))

if __name__=='__main__':comparison(*map(Path,sys.argv[1:]))
