"""Validate two enable-tree edits, all GRT data links and power assignments."""
from pathlib import Path
from collections import Counter
import csv,sys,json
from verify import verify_verilog,cells,groups,sha,require
from shortcut import model_lib,BUF
from valid_report import read_tree

def validate(bus,lib):
    q=bus/'controls';p=bus/'hold';v=bus/'valid'
    for item in (q/'inputs.sha256',q/'saved.sha256',q/'short.ok',q/'power.ok',q/'tree.ok',bus/'supply/controls.ok',p/'short.ok',v/'dump.ok'):require(item)
    assert all(sha(p/k)==sha(q/k) for k in ('paths.tsv','links.tsv'))
    assert sha(p/'after.v')==sha(q/'before.v')
    plan=json.loads((q/'delta.json').read_text())
    assert plan['models']==model_lib(lib) and all(not row['new_overfull'] for row in plan['cost'].values())
    assert {r['lane'] for r in plan['cuts']}=={2,3}
    old=groups(q/'original.tsv')
    expect=groups(q/'trial.tsv')
    raw=groups(v/'guides.tsv')
    assert all(raw[k]==r for k,r in old.items())
    same=lambda t:{k:Counter(z) for k,z in t.items()}
    assert same(expect)==same(groups(q/'reopened.tsv'))
    deleted={};targets={};removed=set();updated={}
    for x in plan['cuts']:
        nets=[x['keep_net']]+x['removed_nets']
        assert len(nets)==len(x['removed_buffers'])+1 and x['to_stage']<x['first_branch']
        for j,cell in enumerate(x['removed_buffers']):deleted[cell]=(nets[j],nets[j+1],BUF)
        targets[x['sink']]=(nets[-1],nets[0])
        removed.update(nets[1:]);updated[nets[0]]=x
    assert len(deleted)==len(removed)==10 and len(targets)==2
    assert removed|updated.keys()==old.keys()
    netlist=verify_verilog(q,deleted,targets)
    cellstats=cells(q,deleted)
    assert (cellstats['before'],cellstats['after'])==(64938,64928)
    supply=(bus/'supply/controls.log').read_text()
    assert 'SUPPLY_AUDIT after 64928 129856 0 0' in supply and 'SUPPLY_DONE' in supply
    read_tree(bus)
    def tree(file):
        with file.open() as f:return list(csv.DictReader(f,delimiter='\t'))
    measured=tree(q/'valid.tsv')
    prior=tree(v/'hold.tsv')
    expected=[]
    for row in prior:
        k=row['net']
        if k in removed:continue
        for x in plan['cuts']:
            if int(row['lane'])!=x['lane']:continue
            if k==x['keep_net']:
                original=next(r for r in prior if r['net']==x['removed_nets'][-1])
                assert original['sink']==x['sink'] and row['driver']==x['source']
                for attr in ('sink','model','pin','x','y','kind'):row[attr]=original[attr]
                row['length_nm']=str(x['new_nm'])
                row['guides']=str(len(expect[k]))
            elif int(row['depth'])>x['to_stage']:
                row['depth']=str(int(row['depth'])-len(x['removed_nets']))
        expected.append(row)
    canonical=lambda seq:Counter(tuple(sorted(row.items())) for row in seq)
    assert canonical(expected)==canonical(measured)
    assert sum(row['kind']=='memory' for row in measured)==16
    assert sum(row['kind']=='logic' for row in measured)==20
    proof=dict(scope='Enable-tree change relative to the hold checkpoint, before detailed routing.',
        nets=len(set(r['net'] for r in measured)),buffers=sum(r['kind']=='buffer' for r in measured),
        write_enables=16,logic_loads=20,unchanged_data_inputs=2048,cells=cellstats,netlist=netlist,
        pre_connection_pg=cellstats['power_after'],resolved_pg=129856,
        sha256={f.name:sha(f) for f in sorted(q.iterdir()) if f.suffix in ['.v','.odb','.tsv','.json'] and f.name!='proof.json'})
    assert proof['nets']==78 and proof['buffers']==74
    return proof

if __name__=='__main__':
    bus,lib=map(Path,sys.argv[1:]);result=validate(bus,lib)
    (bus/'controls/proof.json').write_text(json.dumps(result,indent=2)+'\n')
    print('ENABLE_CHECKED',result['nets'],result['buffers'],result['netlist'])
