"""Relocate a single buffer into the adjacent row. Keep both route grid cells."""
from pathlib import Path
import json,sys,csv
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[1]/'drive'))
from drive_plan import library,space,compatible
if not __debug__:raise ValueError()
def prepare(src,dst,lef):
    initial=src/'BUFx6f'
    assert not (initial/'SS/ok.sha').exists()
    rejects=[ln for ln in (initial/'SS/probe.log').read_text().splitlines() if 'EST-0026' in ln]
    assert len(rejects)==2 and all('place21200/' in ln for ln in rejects)
    lib=library(lef)
    slots,taps=space(src/'grid')
    pins=json.loads((initial/'geometry.json').read_text())
    rows=list(csv.reader((initial/'changes.tsv').open(),delimiter='\t'))
    out=[]
    assert len(rows)==2
    for name,old,new,x,y,d,width,o,l,n in rows:
        assert slots[name]['kind']==old=='BUFx3' and new=='BUFx6f' and n=='1'
        shift=name=='place21200'
        tx,ty=int(d),int(y)-270*shift
        assert tx%54==ty%270==0 and int(width)==lib[new][0]
        test={**slots[name],'y':ty,'orient':'MX'}
        assert compatible(test,lib[new],tx,taps)
        valid=[]
        for s in (src/'grid/rows.tsv').read_text().splitlines():
            ref,a,b,c,e,orient=s.split()
            a,b,c,e=map(int,(a,b,c,e))
            if b==ty and orient=='MX':valid.append(ref)
            if b>=ty+270 or e<=ty or ref==name:continue
            assert tx+int(width)<=a or c<=tx,(ref,tx,ty,a,b,c,e)
        assert len(valid)>10
        for k,p in pins[name]['pins'].items():
            a,b,c,e=p['guide']
            assert b<=ty and ty+270<=e
            p.update(grid_row_nm=[ty,ty+270])
        pins[name].update(old_y=int(y),new_y=ty,old_o=o,new_o='MX')
        out.append([name,old,new,x,y,d,width,o,l,n,ty,'MX'])
    (dst/'changes.tsv').write_text(''.join('\t'.join(map(str,r))+'\n' for r in out))
    (dst/'geometry.json').write_text(json.dumps(pins,indent=2)+'\n')
def reopen(where):
    pins=json.loads((where/'geometry.json').read_text())
    seen=set()
    for line in (where/'reopen.log').read_text().splitlines():
        if not line.startswith('DRIVE_PIN '):continue
        _,n,k,net,x,y=line.split()
        p=pins[n]['pins'][k]
        a,b,c,d=p['guide']
        assert p['net']==net and a<int(x)<c and b<int(y)<d and (n,k) not in seen
        p['restored_pin_nm']=[int(x),int(y)]
        p['edge_margin_nm']=min(int(x)-a,int(y)-b,c-int(x),d-int(y))
        seen.add((n,k))
        print(n,k,p['restored_pin_nm'],p['edge_margin_nm'])
    assert len(seen)==4
    (where/'pin_check.json').write_text(json.dumps(pins,indent=1)+'\n')
if __name__=='__main__':{'prepare':prepare,'reopen':reopen}[sys.argv[1]](*map(Path,sys.argv[2:]))

