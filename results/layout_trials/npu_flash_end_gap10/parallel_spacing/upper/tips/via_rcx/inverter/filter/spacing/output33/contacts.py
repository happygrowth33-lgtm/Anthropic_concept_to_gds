"""Find measured AOI and OAI Y contacts next to M1.S.6, keeping row mirrors and the V2 endpoints."""
from pathlib import Path
from collections import Counter
import hashlib,json,re,csv,sys
if not __debug__:raise RuntimeError()
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[4]/'via_array'))
from move_y import apply,digest
def load(p):return json.loads(p.read_text())
def write(p,value):
    with p.open('x') as f:f.write(json.dumps(value,indent=1)+'\n')
def run(df,neighbors,ctrl,prior,proof,d):
    rec=load(proof);base=load(prior)
    assert rec['low_crop']==base['after'] and rec['low_crop_single_change']['extension_above_halo_nm']==3740
    assert rec['merged_low_crop']==digest(d/'base.gds') and rec['trial']['def']['sha256']==digest(df)
    ref=load(ctrl)
    assert ref['sha256']==base['before'] and len(base['rows'])==len(ref['rows'])==126
    ref['sha256']=base['after']
    for a,b in zip(ref['rows'],base['rows']):
        assert a['core_nm']==b['core_nm'] and a['markers']==b['previous']
        a['markers']=b['trial']
        a['metal_area']=b['metal_area']
    ref['transferred_to']=rec['merged_low_crop']
    ref['evidence']='Prior low metal trial. One M7 endpoint above every halo moved, see crosscheck.json.'
    hits={tuple(box):i for i,r in enumerate(ref['rows']) for k,w,box,l in r['markers'] if k=='M1.S.6' and w=='wires'}
    rows=[r for r in csv.DictReader(neighbors.open()) if r['rule']=='M1.S.6' and r['pin']=='Y']
    by_net={r['net']:r for r in rows}
    assert len(rows)==len(hits)==len(by_net)==33
    assert Counter(r['cell'] for r in rows)==dict(AOI21x1=11,OAI21x1=22)
    inst={r['instance'] for r in rows};cells={};sites={}
    with df.open() as f:
        for line in f:
            if line.startswith('NETS '):break
            if not (' AOI21x1_ASAP7_75t_R ' in line or ' OAI21x1_ASAP7_75t_R ' in line):continue
            _,name,master,_,_,_,xx,yy,_,orient,_=line.split()
            if name in inst:cells[name]=(master.split('_')[0],int(xx),int(yy),orient)
        assert set(cells)==inst and len(inst)==33
        for line in f:
            if line.startswith('END NETS'):break
            if not line.startswith('    - '):continue
            name=line.split()[1]
            if name not in by_net:continue
            r=by_net[name];i=r['instance']
            x,y=int(r['via_x_nm']),int(r['via_y_nm'])
            cell,a,b,o=cells[i]
            lx,ly=x-a,y-b if o=='N' else b+270-y
            assert cell==r['cell'] and o==r['orientation'] and o in ('N','FS')
            assert lx==int(r['local_x_nm']) and lx in (45,387)
            assert ly==int(r['local_y_nm'])==(225 if cell=='AOI21x1' else 45)
            dx=18 if lx==387 else -18
            text=line
            while not text.endswith(';\n'):text+=next(f)
            assert f'( {i} Y )' in text and text.count(f'M1 ( {x} {y} ) VIA12')==1
            ends=[]
            for m,n in re.findall(r'M2 \( (\d+) '+str(y)+r' \) \( (\d+) \* \)',text):
                if x in (int(m),int(n)):ends.append(int(n) if int(m)==x else int(m))
            if name=='_04939_':assert 'M1 ( 602559 1328085 ) VIA12' in text
            stacked=f'M2 ( {x} {y} ) VIA23' in text
            assert int(stacked)+len(ends)==1
            pieces=[t.strip() for t in text.splitlines() if f'M2 ( {x} {y} ) RECT' in t]
            assert bool(pieces)==stacked
            marker=tuple(int(r[k]) for k in ['xmin_dbu','ymin_dbu','xmax_dbu','ymax_dbu'])
            window=hits.pop(marker)
            l,bot,h,top=ref['rows'][window]['core_nm']
            assert l<x-33 and x+33<h and bot<y-28 and y+28<top
            sites[name]=dict(instance=i,cell=cell,local_nm=[lx,ly],center_nm=[x,y],dx_nm=dx,
                             opposite_nm=x if stacked else ends[0],orient=o,stacked=stacked,
                             rect=pieces,marker=marker,window=window)
    assert not hits and sum(q['stacked'] for q in sites.values())==7
    print('Y',len(sites),'stacked',sum(q['stacked'] for q in sites.values()),'dx',Counter(q['dx_nm'] for q in sites.values()),flush=True)
    edits=apply(d/'base.gds',d/'probe.gds',sites)
    assert len(edits['changes'])==59
    write(d/'sites.json',sites);write(d/'reference.json',ref);write(d/'edits.json',edits)
    print(edits['after'])
if __name__=='__main__': run(*map(Path,sys.argv[1:]))
