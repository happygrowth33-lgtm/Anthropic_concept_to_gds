"""Check the complete structural netlist and reopened DB against one isolated ECO."""
from collections import Counter
from pathlib import Path
import csv,json,re,sys
from inputs import require,sha,topology
from shortcut import BUF,from_tsv,terminal
from refine import identity
from plan import adjust,load_room,read,norm,all_edges,all_measure,check,count_vias,length

def verify_verilog(d,deleted,targets):
    """Allow only the explicitly enumerated bypasses in the before/after exports."""
    wires={v[1] for v in deleted.values()}
    found=set()
    seen=set()
    replaced=set()
    expected=Counter()
    for row in (d/'before.v').read_text().split(';'):
        stmt=row.strip()
        parts=stmt.split(None,2)
        if len(parts)==2 and parts[0]=='wire' and parts[1] in wires:
            assert parts[1] not in found
            found.add(parts[1])
            continue
        if len(parts)==3:
            model,name,body=parts
            if name in deleted:
                a,y,expected_model=deleted[name]
                pins=re.findall(r'\.(\w+)\(([^)]+)\)',body)
                assert model==expected_model and name not in seen
                assert re.fullmatch(r'\(\s*\.\w+\(\w+\)(?:,\s*\.\w+\(\w+\))*\s*\)',body)
                assert len(dict(pins))==len(pins)
                assert dict(pins) in [{'A':a,'Y':y},{'A':a,'Y':y,'VDD':'VDD','VSS':'VSS'}]
                seen.add(name)
                continue
            if name in targets:
                a,y=targets[name]
                assert name not in replaced and model.startswith('BUFx')
                assert stmt.count(f'.A({a})')==1
                stmt=stmt.replace(f'.A({a})',f'.A({y})')
                replaced.add(name)
        expected[stmt]+=1
    assert seen==deleted.keys() and replaced==targets.keys() and found==wires
    actual=Counter(x.strip() for x in (d/'after.v').read_text().split(';'))
    assert expected==actual,(list((expected-actual).keys())[:1],list((actual-expected).keys())[:1])
    return dict(after_statements=sum(actual.values()),removed_instances=len(seen),removed_nets=len(found),
                reconnected_inputs=len(replaced),other_changes=0)

def cells(d,deleted):
    def read_cells(p):
        with p.open() as f:
            result={}
            for row in f:
                name,body=row.rstrip('\n').split('\t',1)
                assert name not in result
                result[name]=body
            return result
    old=read_cells(d/'before-cells.tsv')
    new=read_cells(d/'after-cells.tsv')
    counts=lambda a:dict(Counter(x.split('\t')[-1] for x in a.values()))
    stats=dict(before=len(old),after=len(new),power_before=counts(old),power_after=counts(new))
    for cell in deleted:
        assert old.pop(cell).split('\t')[0]==deleted[cell][2]
    assert old==new
    stats['retained_cell_master_orientation_position_pg_changes']=0
    return stats

def groups(path):
    return {k:[norm(r) for r in rows] for k,rows in read(path)[1].items()}

def verify(bus,prior,lib,which='cut'):
    d=bus/which
    for file in ['inputs.sha256','saved.sha256','reopened.ok','short.ok','power.ok']:
        require(d/file)
    require(bus/'dump.ok')
    require(bus/'trim/short.ok')
    plan=json.loads((d/'delta.json').read_text())
    paths,links=topology(bus)
    orig=groups(d/'original.tsv')
    new=groups(d/'trial.tsv')
    ref=from_tsv(bus/'outputs.tsv',set(orig))[1]
    ref.update({k:v for k,v in groups(bus/'trim/trial.tsv').items() if k in orig})
    assert orig==ref
    bynet=lambda table:{k:Counter(v) for k,v in table.items()}
    assert bynet(new)==bynet(groups(d/'reopened.tsv'))
    room=load_room(prior)
    for v,sign in [('original',1),('trial',-1)]:
        for rows in groups(bus/'trim'/(v+'.tsv')).values():adjust(room,rows,sign)
    cost=all_measure(new,all_edges(orig,room.shape),room)
    assert cost==plan['cost'] and not any(x['new_overfull'] for x in cost.values())
    deleted={};targets={};bits=set();oldnets=set();newnets=set()
    for x in plan['cuts']:
        bit,l,h=x['bit'],x['from_stage'],x['to_stage']
        seq=links[bit]
        assert bit not in bits and 0<l<h<len(seq)-1
        bits.add(bit)
        base=seq[l]['net']
        end=seq[h]['sink']
        assert base==x['keep_net'] and end==x['sink'] and seq[l]['driver']==x['source']
        assert x['removed_nets']==[r['net'] for r in seq[l+1:h+1]]
        assert x['removed_buffers']==[r['sink'] for r in seq[l:h]]
        for k in range(l,h):
            name=seq[k]['sink']
            if 'identities' in plan:
                assert re.fullmatch(r'(?:hold|wire)\d+',name)
            else:
                assert seq[k]['model']==BUF and re.fullmatch(r'hold\d+',name)
            assert name not in deleted and name not in targets
            deleted[name]=(seq[k]['net'],seq[k+1]['net'],seq[k]['model'])
        assert end not in targets and end not in deleted
        targets[end]=(seq[h]['net'],base)
        oldnames=[base]+x['removed_nets']
        oldnets.update(oldnames);newnets.add(base)
        assert sum(length(orig[k]) for k in oldnames)==x['old_nm']
        assert sum(count_vias(orig[k]) for k in oldnames)==x['old_vias']
        endpoints=[terminal(orig[base],seq[l],True),terminal(orig[seq[h]['net']],seq[h],False)]
        assert Counter(endpoints)==Counter(t for t in new[base] if t[2])
        assert check(new[base],[(r[4],r[5],1) for r in endpoints])==(x['new_nm'],x['new_vias'])
        merged=seq[l].copy()
        for k in ('sink','in_x','in_y','pin','model'):merged[k]=seq[h][k]
        links[bit]=seq[:l]+[merged]+seq[h+1:]
        for j,r in enumerate(links[bit]):r['stage']=str(j)
        paths[bit]['buffers']=str(len(links[bit])-1)
    assert len(bits)==len(new)==plan['affected'] and len(deleted)==plan['removed']
    identities=Counter(v[2] for v in deleted.values())
    assert identity(lib,set(identities))==plan['models']
    if 'identities' in plan:
        assert identities==plan['identities']
        assert (d/'models.tsv').read_text()==''.join(n+'\t'+deleted[n][2]+'\n' for n in sorted(deleted))
    assert oldnets==orig.keys() and newnets==new.keys()
    assert plan['totals']=={k:sum(x[k] for x in plan['cuts']) for k in ('old_nm','new_nm','old_vias','new_vias')}
    with (d/'links.tsv').open() as f:
        pos=Counter()
        for r in csv.DictReader(f,delimiter='\t'):
            bit=int(r.pop('bit'));assert links[bit][pos[bit]]==r
            pos[bit]+=1
        assert pos=={k:len(v) for k,v in links.items()}
    with (d/'paths.tsv').open() as f:
        seen=set()
        for row in csv.DictReader(f,delimiter='\t'):
            bit=int(row['bit'])
            assert bit not in seen and row==paths[bit]
            seen.add(bit)
        assert seen==paths.keys()
    proof=dict(scope='OpenDB GRT trial. Structural delta to the preceding netlist, not RTL LEC or physical signoff.',
               block='npu_edge_a',ram_inputs=len(paths),macros=len({r['macro'] for r in paths.values()}),
               routed_links=sum(pos.values()),changed_paths=len(bits),reopened_guides=sum(map(len,new.values())),
               endpoints_preserved=2*len(new),capacity=cost,model_hashes=plan['models'],totals=plan['totals'],
               netlist=verify_verilog(d,deleted,targets),cells=cells(d,deleted),
               sha256={f.name:sha(f) for f in sorted(d.iterdir()) if f.suffix in ['.v','.odb','.tsv','.json'] and f.name!='proof.json'})
    return proof

if __name__=='__main__':
    b,p,l=map(Path,sys.argv[1:4])
    case=sys.argv[4] if len(sys.argv)>4 else 'cut'
    proof=verify(b,p,l,case)
    (b/case/'proof.json').write_text(json.dumps(proof,indent=2)+'\n')
    print('VERIFIED',proof['netlist'],proof['cells'])
