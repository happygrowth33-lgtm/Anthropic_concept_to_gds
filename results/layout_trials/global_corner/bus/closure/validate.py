"""Audit only the proposed identity buffer edits. This is not the block LEC."""
from pathlib import Path
from collections import Counter
import sys,json,re
from balance import (pins,access,access_at,BUF,groups,model_lib,sha,require,room_for_bus,
                     all_measure,all_edges,check,table,raw,length)

def netlist(path,remove,change):
    """Reduce one side by a known set of single-load, non-inverting buffers."""
    wires={r[1] for r in remove.values()}
    assert len(wires)==len(remove)
    seen=set();modified=set();wire=set();result=Counter()
    for row in path.read_text().split(';'):
        stmt=row.strip()
        f=stmt.split(None,2)
        if len(f)==2 and f[0]=='wire' and f[1] in wires:
            assert f[1] not in wire
            wire.add(f[1])
            continue
        if len(f)==3:
            model,name,body=f
            if name in remove:
                assert name not in seen and model==BUF
                assert re.fullmatch(r'\(\s*\.\w+\(\w+\)(?:,\s*\.\w+\(\w+\))*\s*\)',body)
                terms=re.findall(r'\.(\w+)\(([^)]+)\)',body)
                assert len(terms)==len(dict(terms))
                a,y=remove[name]
                assert dict(terms) in [{'A':a,'Y':y},{'A':a,'Y':y,'VDD':'VDD','VSS':'VSS'}]
                seen.add(name)
                continue
            if name in change:
                assert name not in modified and model.startswith('BUFx')
                a,y=change[name]
                assert stmt.count(f'.A({a})')==1
                stmt=stmt.replace(f'.A({a})',f'.A({y})')
                modified.add(name)
        result[stmt]+=1
    assert seen==remove.keys() and wire==wires and modified==change.keys()
    return result

def cells(path):
    lines=[line.split('\t') for line in path.read_text().splitlines()]
    mapping={k:v for k,*v in lines}
    assert len(lines)==len(mapping)
    return mapping

def verify(work,bus,prior,lib,q):
    d=work/'inventory';prev=bus/'controls'
    for lock in [d/'ok',prev/'power.ok',prev/'short.ok',q/'inputs.sha256',q/'saved.sha256',q/'short.ok']:require(lock)
    data=json.loads((q/'delta.json').read_text())
    assert data['source']==sha(prev/'short.odb') and data['models']==model_lib(lib)
    for name in ['paths.tsv','links.tsv']:assert sha(prev/name)==sha(q/name)
    assert sha(prev/'after.v')==sha(q/'before.v')
    assert 'BUS_DPL_OK' in (q/'apply.log').read_text() and 'BUS_REOPENED' in (q/'eco_reopen.log').read_text()
    old=groups(q/'original.tsv');new=groups(q/'trial.tsv')
    original=groups(d/'guides.tsv')
    assert old=={k:original[k] for k in old}
    count=lambda g:{k:Counter(rows) for k,rows in g.items()}
    assert count(new)==count(groups(q/'reopened.tsv'))
    free=room_for_bus(bus,prior)
    cost=all_measure(new,all_edges(old,free.shape),free)
    assert cost==data['cost'] and not any(r['new_overfull'] for r in cost.values())
    before=cells(prev/'after-cells.tsv');after=cells(q/'after-cells.tsv')
    n,m=len(before),len(after)
    assert f'SUPPLY_AUDIT after {m} {2*m} 0 0' in (q/'connect.log').read_text()
    terminals=pins(d)
    def box(net,inst,pin):
        rows=[r for r in terminals[net] if r['inst']==inst and r['pin']==pin]
        assert len(rows)==1
        return access(old[net],rows[0])
    seen=set()
    def test(net,start,end):
        assert net not in seen and start and end
        seen.add(net)
        assert Counter([start,end])==Counter(r for r in new[net] if r[2])
        check(new[net],[(t[4],t[5],1) for t in [start,end]])
    cut={};insert={};reduced={};restored={}
    for r in data['cuts']:
        cell=r['cell'];keep=r['keep'];drop=r['drop']
        assert cell not in cut and before.pop(cell)[0]==BUF
        cut[cell]=(keep,drop)
        reduced[r['sink']]=(drop,keep)
        test(keep,box(keep,r['driver'],'Y'),box(drop,r['sink'],'A'))
    for r in data['delays']:
        first=lead=r['lead'];src=box(first,r['driver'],'Y')
        for s in r['stages']:
            x,y=s['x'],s['y']
            assert after.pop(s['name'])==[BUF,s['orient'],str(x),str(y),'VDD=VDD,VSS=VSS']
            assert s['name'] not in insert
            insert[s['name']]=(lead,s['net'])
            test(lead,src,access_at(x+36,y+135))
            src=access_at(x+243,y+135);lead=s['net']
        test(lead,src,box(first,r['sink'],'A'))
        restored[r['sink']]=(lead,first)
    assert old.keys()=={x['lead'] for x in data['delays']}|{r[t] for r in data['cuts'] for t in ('keep','drop')}
    assert before==after and new.keys()==seen and len(insert)==data['inserted'] and len(cut)==data['removed']
    assert len(restored)==len(data['delays']) and len(reduced)==len(cut)
    left=netlist(q/'before.v',cut,reduced);right=netlist(q/'after.v',insert,restored)
    assert left==right,(list((left-right).keys())[:1],list((right-left).keys())[:1])
    endpoints=lambda root:Counter((r['lane'],r['sink'],r['pin'],r['model']) for r in table(root/'valid.tsv') if r['kind']!='buffer')
    assert endpoints(prev)==endpoints(q) and len(endpoints(q))==36
    assert 'VALID_TREE 76 72 16 20' in (q/'valid_tree.log').read_text()
    result=dict(before=n,after=m,original_cells_retained=len(before),retained_changes=0,removed=len(cut),
                added=len(insert),bus_paths=2048,write_control_sinks=36,updated_guides=len(new),
                extra_overfull_edges=0,supply_errors_after_global_connect=0,
                normalized_statements=sum(left.values()),other_netlist_changes=0,
                proof_scope='Identity buffers only, before/after private GRT exports. Final LEC, DRT and signoff outstanding.',
                hashes={name:sha(q/name) for name in ['before.v','after.v','short.odb','reopened.tsv','changes.tsv','delta.json']})
    (q/'structure.json').write_text(json.dumps(result,indent=2)+'\n')
    print('STRUCTURE_OK',n,m,len(cut),len(insert),len(new),len(before),sum(left.values()))
if __name__=='__main__':verify(*map(Path,sys.argv[1:]))
