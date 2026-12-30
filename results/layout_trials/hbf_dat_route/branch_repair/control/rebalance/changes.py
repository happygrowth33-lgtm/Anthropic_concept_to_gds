"""Materialise the selected control-branch strengthening edits. Preserve all other signals."""
from pathlib import Path
import json,sys,csv,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'drive'))
import verify
if not __debug__:raise RuntimeError()
groups={
  'op':{'place24999':'BUFx6f','_065708_':'OR4x2','_065720_':'OR4x2'},
  'valid':{'place20576':'BUFx6f','place20539':'BUFx8'},
  'data':{'place22114':'BUFx4'},
}
def build(src,dest,selected):
    options=json.loads((src/'options.json').read_text())
    rows=[];geometry={}
    for group in selected.split('-'):
        for n,new in groups[group].items():
            assert n not in geometry
            g=options[n];o=g['feasible'][new];b=g['base']
            assert b['y']%270==o['left']%54==0
            for prev in rows:
                if prev[4]==b['y']:assert o['left']+o['width']<=prev[5] or prev[5]+prev[6]<=o['left']
            rows.append([n,g['old'],new,b['x'],b['y'],o['left'],o['width'],b['orient'],b['length'],b['loads'],b['y'],b['orient']])
            geometry[n]=dict(group=group,old=g['old'],new=new,**o)
    (dest/'changes.tsv').write_text(''.join('\t'.join(map(str,row))+'\n' for row in rows))
    (dest/'selected.json').write_text(json.dumps(geometry,indent=1)+'\n')
def validate(root,origin,where):
    dig=verify.digest
    g=json.loads((where/'selected.json').read_text())
    edits={k:(v['old'],v['new']) for k,v in g.items()}
    assert dig(origin/'drive.guide')==dig(where/'drive.guide')
    seen=set()
    with (origin/'drive.v').open() as a,(where/'drive.v').open() as b:
        for old,new in zip(a,b,strict=True):
            if old==new:continue
            key=old.split()[1]
            x,y=edits[key]
            assert key not in seen and old.startswith(' '+x+'_ASAP7_75t_R ') and old.replace(' '+x+'_',' '+y+'_',1)==new
            seen.add(key)
    assert seen==edits.keys()
    expected={(n,p):v for n,r in g.items() for p,v in r['pins'].items()}
    count=len(expected)
    for f in ['apply.log','reopen.log']:
        lines=(where/f).read_text()
        assert '[ERROR' not in lines and 'finished 0 peak' in lines
        assert ('DRIVE_PLACEMENT_OK ' if f=='reopen.log' else 'DRIVE_SAVED ')+str(len(edits)) in lines
        observed=set()
        for line in lines.splitlines():
            if not line.startswith('DRIVE_PIN '):continue
            _,n,p,k,x,y=line.split();x,y=int(x),int(y)
            pin=expected[n,p];assert pin['net']==k and (n,p) not in observed
            a,b,c,d=pin['m1_area']
            distance=min(x-a,y-b,c-x,d-y)
            assert distance>0,(n,p,distance)
            if 'actual_nm' in pin:assert pin['actual_nm']==[x,y]
            pin.update(actual_nm=[x,y],margin_nm=distance)
            observed.add((n,p))
        assert observed==expected.keys()
    (where/'pin_check.json').write_text(json.dumps(g,indent=1)+'\n')
    verify.sat(root,where,edits)
    result=dict(parent_odb_sha256=dig(origin/'drive.odb'),trial_odb_sha256=dig(where/'drive.odb'),
        guides_sha256=dig(where/'drive.guide'),unchanged_guides=True,pin_count=count,edits=edits,
        min_margin_nm=min(p['margin_nm'] for p in expected.values()),placement=True,
        netlist_sha256=dig(where/'drive.v'),boolean_proofs=['SS','TT','FF'])
    (where/'checked.json').write_text(json.dumps(result,indent=2)+'\n')
    print('REPLAYED',len(seen),count,result['min_margin_nm'])
if __name__=='__main__':
    if sys.argv[1]=='build':build(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4])
    else:
        assert sys.argv[1]=='check'
        validate(*map(Path,sys.argv[2:]))
