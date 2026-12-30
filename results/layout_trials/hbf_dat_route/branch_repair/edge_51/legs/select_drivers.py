"""Change only the two final, unshared SRAM address drivers."""
import json,sys,csv,itertools
from pathlib import Path
src=Path(__file__).resolve().parent
sys.path[:0]=[str(src.parents[1]),str(src.parents[1]/'drive')]
from drive_plan import space,library,compatible,boxes,overlap
import cone,verify
if not __debug__:raise ValueError('enable assertions')
def plan(root,base,ref,out,model):
    lef=root/'OpenROAD-flow-scripts/flow/platforms/asap7/lef/asap7sc7p5t_28_R_1x_220121a.lef'
    tree=cone.trace(ref/'after.v')
    slots,taps=space(base)
    lib=library(lef)
    rows=[]
    coverage={}
    assert model in ['BUFx2','BUFx4','BUFx4f','BUFx5','BUFx6f']
    for bit,cell in [(1,'place21200'),(3,'place21218')]:
        net=f'u_wr.bank[1].u_data.m.col[3].u_ram'
        paths=tree[bit]['paths']
        assert len(paths)==8 and paths[net][-1][0]==cell
        assert all(all(leg[0]!=cell for leg in p) for k,p in paths.items() if k!=net)
        item=slots[cell]
        old=item['kind']
        assert item['loads']==1 and old=='BUFx3'
        x,y=item['x'],item['y']
        assert compatible(item,lib[old],x,taps)
        w=lib[model][0]
        options=[]
        for u in range(x-54*item['left'],item['x2']+54*item['right']-w+1,54):
            if not compatible(item,lib[model],u,taps):continue
            points={}
            for pin,(wire,a,b,n) in item['pins'].items():
                assert n==2 and pin in ('A','Y')
                tap=min(taps[wire],key=lambda r:max(r[0]-a,a-r[2],r[1]-b,b-r[3],0))
                quality=max(overlap(box,tap) for box in boxes(item,lib[model],u,pin))
                assert quality>=16
                points[pin]=dict(net=wire,guide=tap,overlap_nm=quality)
            options.append(((min(p['overlap_nm'] for p in points.values()),-abs(2*u+w-x-item['x2']),-abs(u-x)),u,points))
        _,dest,points=max(options)
        coverage[cell]=dict(bit=bit,ram=net,endpoint=net+f'/raddr[{bit}]',locations=len(options),pins=points)
        rows.append([cell,old,model,x,y,dest,w,item['orient'],item['length'],item['loads']])
        print(cell,old,model,dest,y,len(options))
    assert abs(rows[0][4]-rows[1][4])>=270
    (out/'changes.tsv').write_text(''.join('\t'.join(map(str,o))+'\n' for o in rows))
    (out/'geometry.json').write_text(json.dumps(coverage,indent=1)+'\n')
def check(root,base,ref,out,model):
    edits={s[0]:(s[1],s[2]) for s in csv.reader((out/'changes.tsv').open(),delimiter='\t')}
    assert len(edits)==2 and all(p==('BUFx3',model) for p in edits.values())
    dig=verify.digest
    assert dig(ref/'after.guide')==dig(out/'drive.guide')
    assert dig(ref/'trial.odb')==json.loads((src.parent/'measured/checked.json').read_text())['trial_odb_sha256']
    seen=set()
    with (ref/'after.v').open() as original,(out/'drive.v').open() as candidate:
        for a,b in zip(original,candidate,strict=True):
            if a==b:continue
            name=a.split()[1]
            old,new=edits[name]
            assert name not in seen and a.startswith(' '+old+'_ASAP7_75t_R ')
            assert a.replace(' '+old+'_',' '+new+'_',1)==b
            seen.add(name)
    assert seen==edits.keys()
    pins={(s[0],s[1]):s[2] for s in csv.reader((base/'pins.tsv').open(),delimiter='\t') if s[0] in seen}
    assert len(pins)==4
    log=(out/'reopen.log').read_text()
    assert 'DRIVE_PLACEMENT_OK 2' in log and 'finished 0 peak' in log and '[ERROR' not in log
    for ln in log.splitlines():
        if ln.startswith('DRIVE_PIN '):
            _,name,p,n,u,v=ln.split()
            assert pins.pop((name,p))==n
    assert not pins
    verify.sat(root,out,edits)
    result=dict(parent_odb_sha256=dig(ref/'trial.odb'),trial_odb_sha256=dig(out/'drive.odb'),guides_sha256=dig(out/'drive.guide'),unchanged_guides=True,
                pin_count=4,edits=edits,placement=True,netlist_sha256=dig(out/'drive.v'),boolean_proofs=['SS','TT','FF'])
    (out/'checked.json').write_text(json.dumps(result,indent=2)+'\n')
    print('Checked both drivers, all four pins, full netlist and guide file, placement and three local equivalence proofs')
if __name__=='__main__':
    {'plan':plan,'check':check}[sys.argv[1]](*map(Path,sys.argv[2:6]),sys.argv[6])

