"""Check the fixed feedthrough DEF and generate an isolated M6/V6/M7 GDS screen."""
from pathlib import Path
import re,csv,json,sys
import klayout.db as db
d=Path(sys.argv[1])
def lines(fn):return list(csv.DictReader((d/fn).open(),delimiter='\t'))
selected={r['net']:r for r in lines('jogs.tsv')}
plan={r['net']:r for r in lines('bypass.tsv')}
term={r['port']:r for r in lines('terminals.tsv') if r['port'].startswith(('by_i[','by_o['))}
assert len(term)==4096 and len(plan)==2048 and len(selected)==30
design=(d/'full.def').read_text()
for rule in ['TRACKS X 16 DO 10031 STEP 64 LAYER M7 ;','TRACKS Y 16 DO 2106 STEP 64 LAYER M6 ;','CUTSIZE 288 32  + LAYERS M6 V6 M7  + CUTSPACING -208 48  + ENCLOSURE 0 8 0 0  + ROWCOL 4 1']:
    assert rule in design
signals=design.split('\nNETS ',1)[1].split('END NETS')[0]
assert signals.count('+ FIXED M7 ')==2048 and signals.count('VIA67')==120
lay=db.Layout();lay.dbu=.00025
cell=lay.create_cell('mid_bypass_screen')
indices={k:lay.layer(v,0) for k,v in {'M6':60,'V6':65,'M7':70}.items()}
def box(ly,a,b,c,e):
    assert c>a and e>b
    cell.shapes(indices[ly]).insert(db.Box(a*4,b*4,c*4,e*4))
def via(x,y):
    box('V6',x-16,y-16,x+16,y+16)
    box('M6',x-27,y-16,x+27,y+16)
    box('M7',x-16,y-27,x+16,y+27)
seen=set();length=0
for line in signals.split('\n    - '):
    if not line.startswith('by_i['):continue
    name=line.split()[0]
    assert name in plan and name not in seen
    seen.add(name)
    p=plan[name];x=int(p['x_nm'])
    out=name.replace('by_i','by_o')
    assert set(re.findall(r'\( PIN (\S+) \)',line))=={name,out}
    for pin in [name,out]:
        v=term[pin]
        xy=list(map(int,[v[k] for k in ['x1','y1','x2','y2']]))
        assert v['net']==name and v['layer']=='M7' and xy==[x-16,134700 if pin==name else 0,x+16,134784 if pin==name else 84]
        box('M7',*xy)
    path=' '.join(line.split('+ FIXED M7 ')[1].split())
    length+=134700
    if name not in selected:
        assert path==f'( {x} 42 ) ( * 134742 ) ;' and p['status']=='direct'
        box('M7',x-16,26,x+16,134758)
    else:
        v=selected[name];a,b,h=map(int,[v['via_x_nm'],v['lower_nm'],v['upper_nm']])
        assert int(v['x_nm'])==x and p['status']=='blocked'
        assert path==f'( {x} 42 ) ( * {b} ) VIA67 ( {a} * ) VIA67 ( * {h} ) VIA67 ( {x} * ) VIA67 ( * 134742 ) ;',path
        for y in [b,h]:
            via(x,y);via(a,y)
            box('M6',min(a,x)-16,y-16,max(a,x)+16,y+16)
        box('M7',x-16,26,x+16,b+16)
        box('M7',a-16,b-16,a+16,h+16)
        box('M7',x-16,h-16,x+16,134758)
        length+=2*abs(x-a)
assert seen==set(plan)
# Draw M6/M7 power rectangles at their actual dbSBox extents.
coord={}
for ly,fn in [('M6','horiz.tsv'),('M7','straps.tsv')]:
    lines_=(d/fn).read_text().splitlines()
    for row in lines_:
        rail,*coords=row.split()
        x,y,u,v=map(int,coords)
        box(ly,x,y,u,v)
        ctr=(x+u)//2 if ly=='M7' else (y+v)//2
        assert (ly,ctr) not in coord
        coord[ly,ctr]=rail
power_vias=set()
for x,y in re.findall(r'\( (\d+) (\d+) \) via6_7_288_288_4_1_80_80',design):
    a,b=int(x),int(y)
    assert coord['M6',b]==coord['M7',a]
    power_vias.add((a,b))
    for off in (-120,-40,40,120):box('V6',a-144,b+off-16,a+144,b+off+16)
expected={(x,y) for (k,x),v in coord.items() if k=='M7' for (j,y),u in coord.items() if j=='M6' and v==u}
assert len(power_vias)==7378 and power_vias==expected
path=d/'through.gds';lay.write(str(path))
rep=db.Layout();rep.read(str(path))
islands={}
for k,idx in indices.items():
    pre=db.Region(cell.begin_shapes_rec(idx))
    post=db.Region(rep.top_cell().begin_shapes_rec(rep.layer(lay.get_info(idx))))
    assert (pre^post).is_empty()
    islands[k]=int(post.merged().size())
assert islands=={'M6':62+60,'V6':120+7378*4,'M7':2048+60+238},islands
data=dict(direct=2018,jogs=30,signals=len(seen),ports=len(term),signal_vias=120,m6_rails=62,m7_rails=238,pdn_via_arrays=len(power_vias),metal_nm=length,extra_nm=length-134700*2048,merged_shapes=islands,
          scope='M6, V6 and M7 through signals with their terminals, upper power straps and matching power cuts. No other logic or signal routes.')
(d/'geometry.json').write_text(json.dumps(data,indent=2)+'\n')
print('GEOMETRY_OK',data)
