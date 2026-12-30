"""Create an isolated cell-and-filler trial around exactly three new SS transitions."""
from pathlib import Path
import sys,json,re,csv
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
from choose import digest,components,short,long
from patch import reference,apply
if not __debug__:raise RuntimeError()
def prep(added,main,where):
    with added.open() as f:
        tests=[p for p in csv.DictReader(f) if p['right_cell'].startswith('FILLER')]
    assert len(tests)==3
    assert digest(main)==json.loads((here.parent/'measured/verified.json').read_text())['edits']['def']['sha256']
    pts={(int(p['reg_x_nm']),int(p['reg_y_nm'])) for p in tests}
    cells={(x,y):[k.replace('\\',''),m,x,y,o] for k,m,x,y,o in components(main) if (x,y) in pts or (x-1080,y) in pts}
    assert len(cells)==6
    contacts={}
    selected={p['source_net']:p for p in tests}
    with main.open() as f:
        for row in f:
            if not row.startswith('    - _'):continue
            net=row.split()[1]
            if net not in selected or '+ USE SIGNAL' not in row:continue
            p=selected[net]; x,y=int(p['reg_x_nm']),int(p['reg_y_nm'])
            assert '( '+p['register']+' QN )' in row.replace('\\','') and '( '+p['inverter']+' A )' in row
            while not row.rstrip().endswith(';'):row+=next(f)
            points=[(int(s),int(t)) for s,t in re.findall(r'M1 \( (\d+) (\d+) \) VIA12',row)]
            [via]=[(s,t) for s,t in points if x+1000<s<x+1070 and y<t<y+270]
            assert len(points)==2
            contacts[net]=via
            if len(contacts)==3:break
    edits=[]
    base=where/'base.gds'
    raw=base.read_bytes()
    cases=[]
    for p in tests:
        x,y=int(p['reg_x_nm']),int(p['reg_y_nm'])
        old,spacer=cells[x,y],cells[x+1080,y]
        assert old==[p['register'],'DFFHQNx1_ASAP7_75t_R',x,y,'N']
        assert spacer[1]==p['right_cell'] and spacer[1] in (short,long) and spacer[-1]=='N'
        new=[old[0],'DFFHQNx2_ASAP7_75t_R',x,y,'N']
        remain=None if spacer[1]==short else [spacer[0],short,x+1134,y,'N']
        for a,b in [(old,new),(spacer,remain)]:
            prior=reference(a)
            assert raw.count(prior)==1
            edits.append([raw.index(prior),prior,reference(b)])
        cases.append(dict(source=p['source_net'],register=old[0],inv=p['inverter'],via=contacts[p['source_net']],
                          x=x,y=y,filler=spacer[1].split('_')[0]))
    trial=where/'trial.gds'
    apply(base,trial,sorted(edits))
    result=dict(input_def=digest(main),before=digest(base),after=digest(trial),cases=cases)
    (where/'cases.json').write_text(json.dumps(result,indent=2)+'\n')
    print('REGISTER_TRIAL',len(edits),contacts)
if __name__=='__main__':prep(*map(Path,sys.argv[1:]))
