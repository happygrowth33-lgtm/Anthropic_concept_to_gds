"""Create another local-only trial for the remaining 17 original low-metal markers."""
from pathlib import Path
from collections import Counter,defaultdict
import csv,json,sys,re,hashlib
if not __debug__:raise RuntimeError()
base=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(base/'output33'))
import move_y
def read(f):return json.loads(f.read_text())
def save(f,r):
    with f.open('x') as out:out.write(json.dumps(r,indent=1)+'\n')
def run(folder,src,table,df,patch):
    extra=read(src/'comparison.json')
    ref=read(src/'reference.json')
    assert move_y.digest(df)==read(patch)['def']['source']
    prior=read(patch)['def']['changes']
    assert move_y.digest(folder/'base.gds')==extra['after']==read(patch)['low_crop']
    keys=defaultdict(list)
    for i,(row,new) in enumerate(zip(ref['rows'],extra['rows'],strict=True)):
        assert new['previous']==row['markers'] and row['core_nm']==new['core_nm']
        row['markers']=new['trial'];row['area_dbu2']=new['metal_area']
        row.pop('metal_area',None)
        for k,w,box,text in row['markers']:
            if w=='wires':keys[i].append((k,*box))
    assert len(keys)==16 and Counter(t[0] for records in keys.values() for t in records)=={'M1.S.2':7,'V1.S.4':10}
    bins={k:i for i,h in keys.items() for k in h}
    who={}
    for r in csv.DictReader(table.open()):
        k=(r['rule'],*[int(r[t]) for t in ['xmin_dbu','ymin_dbu','xmax_dbu','ymax_dbu']])
        if k not in bins:continue
        i=bins[k];p='Y' if r['cell'] in ('AOI211x1','NAND2x1') else 'A2' if i in (28,106,118) else 'B'
        if r['pin']!=p:continue
        n=r['net']
        if n in who:assert i==who[n][0]==28 and r['via_x_nm']==who[n][1]['via_x_nm']
        who[n]=i,r
    assert len(who)==16 and set(who).isdisjoint({row[1] for row in prior})
    assert Counter(r['cell'] for i,r in who.values())==dict(NAND2x1=7,OAI21x1=4,AOI21x1=1,AOI211x1=4)
    inst={r['instance'] for i,r in who.values()};cells={};sites={}
    with df.open() as f:
        for line in f:
            if line.startswith('NETS '):break
            if not line.startswith('    - _'):continue
            t=line.split()
            if t[1] in inst:
                cells[t[1]]=(t[2].split('_')[0],int(t[-5]),int(t[-4]),t[-2])
        assert set(cells)==inst and len(inst)==16
        for line in f:
            if line.startswith('END NETS'):break
            if not line.startswith('    - '):continue
            n=line.split()[1]
            if n not in who:continue
            i,r=who[n]
            x,y=int(r['via_x_nm']),int(r['via_y_nm'])
            instance,pin=r['instance'],r['pin'];cell,a,b,o=cells[instance]
            assert cell==r['cell'] and o==r['orientation'] and o in ('N','FS')
            lx,ly=x-a,y-b if o=='N' else b+270-y
            assert lx==int(r['local_x_nm']) and ly==int(r['local_y_nm'])
            dx=18 if lx in (279,549) else -18
            assert (cell,pin,lx) in {('NAND2x1','Y',279),('NAND2x1','Y',207),('AOI211x1','Y',549),('OAI21x1','B',99),('OAI21x1','B',261),('OAI21x1','A2',225),('AOI21x1','A2',225)}
            s=line
            while not s.endswith(';\n'):s+=next(f)
            assert f'( {instance} {pin} )' in s and s.count(f'M1 ( {x} {y} ) VIA12')==1
            ends=[]
            for l,h in re.findall(r'M2 \( (\d+) '+str(y)+r' \) \( (\d+) \* \)',s):
                if x in (int(l),int(h)):ends.append(int(h) if x==int(l) else int(l))
            stacked=f'M2 ( {x} {y} ) VIA23' in s
            rect=[t.strip() for t in s.splitlines() if f'M2 ( {x} {y} ) RECT' in t]
            assert bool(rect)==stacked
            if n=='_00020_':
                # Preserve its original eastbound M2 and V2. Add a westbound 18 nm link.
                assert ends==[x+576] and stacked and dx==-18
            else:assert len(ends)+int(stacked)==1
            l,bot,h,top=ref['rows'][i]['core_nm']
            assert l<x-33 and x+33<h and bot<y-28 and y+28<top
            sites[n]=dict(instance=instance,pin=pin,cell=cell,orient=o,local_nm=[lx,ly],center_nm=[x,y],
                          dx_nm=dx,stacked=stacked,rect=rect,opposite_nm=x if stacked else ends[0],
                          markers=keys[i],window=i)
    assert set(sites)==set(who) and sum(v['stacked'] for v in sites.values())==4
    ref['sha256']=extra['after'];ref.pop('transferred_to',None);ref['tag']='R2-outputs33'
    ref['evidence']='Measured 126 windows after 33 output moves. Projection matches reproduced full GDS.'
    edits=move_y.apply(folder/'base.gds',folder/'probe.gds',sites)
    assert len(edits['changes'])==28 and edits['before']==ref['sha256']
    for k,v in [('sites',sites),('edits',edits),('reference',ref)]:save(folder/(k+'.json'),v)
    print('17 original wire markers in 16 windows, 28 changed GDS elements.',edits['after'])
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
