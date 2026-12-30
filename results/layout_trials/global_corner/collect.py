"""Verify completed corner replays before exporting any timing data."""
from pathlib import Path
from collections import Counter
import csv
import gzip
import hashlib
import json
import re
import sys

here=Path(__file__).resolve().parent
out=here/'measured'

def sha(p):
    # Compare the original digest even when an earlier trial has been archived.
    if p.name=='short.odb' and not p.exists() and p.with_suffix('.odb.zst').is_file():
        import subprocess
        with subprocess.Popen(['zstd','-qdc',str(p.with_suffix('.odb.zst'))],stdout=subprocess.PIPE) as proc:
            digest=hashlib.file_digest(proc.stdout,'sha256').hexdigest()
            if proc.wait():raise ValueError(f'Cannot read archived database {p}')
            return digest
    with p.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def require(file):
    for row in file.read_text().splitlines():
        h,p=row.split('  ',1)
        assert sha(Path(p))==h,p

def export(p,dest):
    dest.parent.mkdir(exist_ok=True,parents=True)
    data=p.read_bytes()
    if dest.suffix=='.gz':
        data=gzip.compress(data,mtime=0)
    if not dest.exists() or dest.read_bytes()!=data:
        dest.write_bytes(data)

def one(pattern,text):
    hits=re.findall(pattern,text,re.M)
    assert len(hits)==1,(pattern,hits[:5])
    return hits[0]

def measurement(d,corner,variant):
    require(d/(corner+'.ok'))
    manifest=d/(corner+'.json')
    record=json.loads(manifest.read_text())
    info=record['inputs']
    block=record['block']
    assert (variant!='original')==('guided_odb' in info)
    assert info['check.tcl']==sha(d/'check.tcl')
    assert record['corner']==corner
    log=d/(corner+'.log')
    text=log.read_text()
    assert f'GRT_VALIDATED {block} {corner} {sha(manifest)}' in text
    assert 'finished 0 peak' in text and 'stopping only' not in text and '[ERROR' not in text
    lat=float(one(r'^GRT_DONE '+block+' '+corner+r' ([-\d.]+)$',text))
    tags=re.findall(r'^GRT_ESTIMATE asap7 '+block+' '+corner+r' (\w+) ([-\d.]+)$',text,re.M)
    vals={k:float(v) for k,v in tags}
    assert len(vals)==len(tags) and vals['check_ps']==1000
    assert abs((vals['tree_min_ps']+vals['tree_max_ps'])/2-lat)<0.051
    own,common=text.split('GRT_RULE\n')
    def field(name,part):
        return float(one(r'^'+name+r' ([-\d.]+)$',part))
    setup=field('worst slack max',own)
    hold=field('worst slack min',own)
    rule=field('worst slack max',common)
    for a,b in [(setup,vals['setup_wns_ps']),(hold,vals['hold_wns_ps']),
                (rule,min(vals['setup_reg_ps'],vals['setup_pins_rule_ps']))]:
        assert abs(a-b)<=0.051,(a,b,block,corner)
    violations=re.findall(r'^GRT_OVER slew (\S+)\s+([\d.]+)\s+([\d.]+)\s+([-\d.]+) \(VIOLATED\)',text,re.M)
    if block!='mac_tile_fp4_core':
        assert len(violations)==int(vals['slew_violations'])
    results=dict(block=block,variant=variant,corner=corner,virtual_clock_ps=lat,
                 own_setup_ps=setup,common_setup_ps=rule,internal_setup_ps=vals['setup_reg_ps'],
                 pin_setup_200ps=vals['setup_pins_rule_ps'],hold_ps=hold,
                 own_setup_tns_ps=field('tns max',own),common_setup_tns_ps=field('tns max',common),
                 hold_tns_ps=field('tns min',own),slew=int(vals['slew_violations']),
                 cap=int(vals['cap_violations']),fanout=int(vals['fanout_violations']),
                 macro_clock_slew_ps=vals.get('clock_slew_at_macros_ps'),max_failing_slew_ps=max((float(r[2]) for r in violations),default=None))
    dest=out/block/variant
    export(log,dest/(log.name+'.gz'))
    export(manifest,dest/manifest.name)
    export(d/'check.tcl',dest/'check.tcl')
    return results,info

def conduct(q):
    output=[]
    for d in sorted((q/'corners').glob('*_asap7_*')):
        for corner in ('TT','FF','SS'):
            if not (d/(corner+'.ok')).is_file():
                continue
            row,info=measurement(d,corner,'original')
            output.append(row)
            if row['block'] in ('npu_edge_a','npu_edge_b'):
                sub=q/'edge'/row['block']
                for variant,folder in [('short',sub),('capacity',sub/'capacity'),('fullchain',sub/'fullchain')]:
                    if not (folder/'sta'/(corner+'.ok')).exists():
                        continue
                    require(folder/'short.ok')
                    trial,changed=measurement(folder/'sta',corner,variant)
                    assert changed.pop('guided_odb')==sha(folder/'short.odb') and changed==info
                    output.append(trial)
    assert len(set((v['block'],v['variant'],v['corner']) for v in output))==len(output)
    for short in ('npu_edge_a','npu_edge_b'):
        d=q/'edge'/short
        require(d/'ok')
        n=int(one(r'^EDGES_DONE '+short+r' pins=(\d+) nets=\d+$',(d/'trace.log').read_text()))
        baseline=next(v for v in output if v['block']==short and v['variant']=='original' and v['corner']=='TT')
        assert n==baseline['slew']
        for fn in ['endpoints.tsv','violations.tsv','trace.log']:
            export(d/fn,out/short/fn)
        if (d/'short.ok').exists():
            require(d/'short.ok')
            for fn in ['original.tsv','trial.tsv','reopened.tsv','delta.json','edge_apply.log','guide-reopen.log']:
                export(d/fn,out/short/fn)
        require(d/'grid.ok')
        require(d/'capacity/short.ok')
        export(d/'original.tsv',out/short/'original.tsv')
        a=short=='npu_edge_a'
        name='apply_a.log' if a else 'edge_apply.log'
        v=d/'capacity'
        for fn in ['original.tsv','trial.tsv','reopened.tsv','delta.json',name,'guide-reopen.log']:
            export(v/fn,out/short/'capacity'/fn)
        for fn in ['M5.bin','M6.bin','M7.bin']:
            export(d/fn,out/short/'grid'/(fn+'.gz'))
        export(d/'grid.log',out/short/'grid/grid.log')
        delta=json.loads((v/'delta.json').read_text())
        assert not sum(t['new_overfull'] for t in delta['revised'].values())
        def guides(fn):return [v.split('\t') for v in (d/'capacity'/fn).read_text().splitlines()[1:]]
        before,after,reopened=map(guides,['original.tsv','trial.tsv','reopened.tsv'])
        assert len(reopened)==len(after)==delta['guides']
        assert sorted(reopened)==sorted(after)
        assert set(r[0] for r in before)==set(r[0] for r in after)==set(row['net'] for row in delta['changes'])
        assert sorted(r for r in before if r[3]=='1')==sorted(r for r in after if r[3]=='1')
        if a and (d/'fullchain/short.ok').exists():
            v=d/'fullchain'
            for f in ('ok','inputs.sha256','short.ok'):require(v/f)
            assert (d/'holds/original.tsv').read_bytes()==(v/'original.tsv').read_bytes() or sorted((d/'holds/original.tsv').read_text().splitlines())==sorted((v/'original.tsv').read_text().splitlines())
            def items(fn):return (v/fn).read_text().splitlines()[1:]
            assert sorted(items('trial.tsv'))==sorted(items('reopened.tsv'))
            def ends(fn):return sorted(r for r in items(fn) if r.split()[3]=='1')
            assert len(ends('trial.tsv'))==48 and ends('trial.tsv')==ends('original.tsv')
            trial=json.loads((v/'delta.json').read_text())
            assert all(t['new_overfull']==0 for t in trial['combined_load'].values())
            assert sum(row['changed'] for row in trial['changes'])==7
            for fn in ['TT.txt','FF.txt','original.tsv','targets.log','endpoints.tsv','inspect.tcl','inspect.log','violations.tsv','grid.log','grid.tcl']:
                export(d/'holds'/fn,out/short/'holds'/fn)
            for fn in ['M2.bin','M3.bin']:
                export(d/'holds'/fn,out/short/'holds'/(fn+'.gz'))
            export(d/'M4.bin',out/short/'grid/M4.bin.gz')
            export(d/'chain/delta.json',out/short/'chain/delta.json')
            for fn in ['trial.tsv','original.tsv','delta.json','apply_chain.log','reopened.tsv','guide-reopen.log']:
                export(v/fn,out/short/'fullchain'/fn)
    result=dict(scope='1,000 ps, global routing parasitics only. No extracted wires. The 200 ps column uses the project rule. Separate own I/O timing includes the original boundary delays. Hold is evaluated under the original constraints.',
                checks=output)
    with (out/'timing.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(output[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(output)
    (out/'timing.json').write_text(json.dumps(result,indent=2)+'\n')
    for row in output:
        print(*(row[k] for k in ['block','variant','corner','common_setup_ps','hold_ps','slew','macro_clock_slew_ps']))

if __name__=='__main__':conduct(Path(sys.argv[1]))
