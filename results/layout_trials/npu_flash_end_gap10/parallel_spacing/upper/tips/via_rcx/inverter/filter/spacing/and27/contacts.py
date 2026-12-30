"""Select only measured AND3x1 outputs with VIA12 at local (279,45) nm."""
from pathlib import Path
import json,re,sys,csv,hashlib
from collections import Counter
if not __debug__:raise RuntimeError('Enable checks')
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[4]/'via_array'))
from change import apply,digest
def select(defpath,where,neighbors,base):
    assert digest(defpath)==json.loads((here.parents[1]/'measured/verified.json').read_text())['edits']['def']['sha256']
    with neighbors.open() as f:
        rows=[r for r in csv.DictReader(f) if r['rule']=='M1.S.2' and r['cell']=='AND3x1' and r['pin']=='Y']
    assert len(rows)==27 and all((r['local_x_nm'],r['local_y_nm'])==('279','45') for r in rows)
    match={r['net']:r for r in rows}
    inst={r['instance'] for r in rows}
    assert len(match)==len(inst)==27
    plan=json.loads((base/'plan.json').read_text())
    ref=json.loads((base/'I126.json').read_text())
    assert ref['sha256']==digest(base/'I126.gds')
    cells={};sites={}
    with defpath.open() as f:
        for line in f:
            if line.startswith('NETS '):break
            if ' AND3x1_ASAP7_75t_R ' in line:
                _,name,_,_,_,_,xx,yy,_,orient,_=line.split()
                if name in inst:cells[name]=(int(xx),int(yy),orient)
        assert set(cells)==inst
        for line in f:
            if line.startswith('END NETS'):break
            if not line.startswith('    - '):continue
            name=line.split()[1]
            if name not in match:continue
            lines=[line]
            while not lines[-1].endswith(';\n'):lines.append(next(f))
            r=match[name];i=r['instance'];x,y=int(r['via_x_nm']),int(r['via_y_nm'])
            a,b,o=cells[i]
            assert o==r['orientation'] and (x-a,y-b if o=='N' else b+270-y)==(279,45)
            s=''.join(lines)
            assert f'( {i} Y )' in s and s.count(f'M1 ( {x} {y} ) VIA12')==1
            ends=[]
            for m,n in re.findall(r'M2 \( (\d+) '+str(y)+r' \) \( (\d+) \* \)',s):
                if x in (int(m),int(n)):ends.append(int(n) if int(m)==x else int(m))
            stacked=f'M2 ( {x} {y} ) VIA23' in s
            assert int(stacked)+len(ends)==1,(name,ends,stacked)
            pieces=[t.strip() for t in lines if f'M2 ( {x} {y} ) RECT' in t]
            assert bool(pieces)==stacked,(name,pieces,stacked)
            marker=[int(r[k]) for k in ['xmin_dbu','ymin_dbu','xmax_dbu','ymax_dbu']]
            close=[k for k,t in enumerate(ref['rows']) if any(m[0]=='M1.S.2' and m[1]=='wires' and m[2]==marker for m in t['markers'])]
            assert len(close)==1
            L,B,R,T=ref['rows'][close[0]]['core_nm']
            assert L<x-30 and x+30<R and B<y-30 and y+30<T
            sites[name]=dict(instance=i,center_nm=[x,y],opposite_nm=x if stacked else ends[0],orient=o,
                stacked=stacked,rect=pieces,marker=marker,window=close[0])
    assert set(sites)==set(match)
    print('Sites',len(sites),'stacked',sum(r['stacked'] for r in sites.values()),'orient',Counter(q['orient'] for q in sites.values()),flush=True)
    (where/'sites.json').write_text(json.dumps(sites,indent=1)+'\n')
    edits=apply(base/'I126.gds',where/'probe.gds',sites)
    (where/'edits.json').write_text(json.dumps(edits,indent=1)+'\n')
    print('Local GDS',edits['sites'],len(edits['changes']),edits['after'])
if __name__=='__main__':select(*map(Path,sys.argv[1:]))
