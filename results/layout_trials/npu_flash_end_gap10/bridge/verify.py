"""Compare the entire reopened DEF to the input, then trace drawn signal shapes and power.

Render M5 to M7 of the lane-link channel only. Include unselected pin
rectangles and actual rail and power-cut boxes near the channel. This
does not check other routes, standard cells, lower metal or macro interiors.
"""
from collections import Counter,defaultdict
from pathlib import Path
import csv,gzip,hashlib,json,re,sys
import klayout.db as db

d=Path(sys.argv[1])
def rows(name):
    with (d/name).open() as f:
        return list(csv.DictReader(f,delimiter='\t'))
def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()
plan=json.loads((d/'plan.json').read_text())
assert all(digest(d/f)==h for f,h in plan['input_sha256'].items())
design=(d/'routed.def').read_text()
base,n=re.subn(r'\n      \+ FIXED M5 [^;]+;', ' ;',design)
assert n==3007 and hashlib.sha256(base.encode()).hexdigest()==digest(d/'base.def')
for line in ['TRACKS X 12 DO 13536 STEP 48 LAYER M5','TRACKS Y 16 DO 21040 STEP 64 LAYER M6',
             'TRACKS X 16 DO 10152 STEP 64 LAYER M7','CUTSIZE 24 288  + LAYERS M5 V5 M6  + CUTSPACING 34 34',
             'CUTSIZE 288 32  + LAYERS M6 V6 M7  + CUTSPACING -208 48  + ENCLOSURE 0 8 0 0  + ROWCOL 4 1']:
    assert line in base
del base
routed={key:(' '.join(ends.split()),' '.join(path.split())) for key,ends,path in
        re.findall(r'\n    - (\S+) ([^\n]+?) \+ USE SIGNAL\n      \+ FIXED M5 ([^;]+);',design)}
assert len(routed)==3007
del design
lay=db.Layout()
lay.dbu=0.00025
cell=lay.create_cell('flash_link_short')
shapes={k:cell.shapes(lay.layer(k,0)) for k in (50,55,60,65,70)}
buckets=defaultdict(list)
owner=[]
parent=[]
pins=defaultdict(list)
def find(i):
    while parent[i]!=i:
        parent[i]=parent[parent[i]]
        i=parent[i]
    return i
def box(name,ly,x,y,u,v):
    assert x<u and y<v,(name,ly,x,y,u,v)
    shapes[ly].insert(db.Box(x*4,y*4,u*4,v*4))
    idx=len(parent)
    parent.append(idx)
    owner.append(name)
    for ix in range(x//512,u//512+1):
        for iy in range(y//1024,v//1024+1):
            for other in [ly-5,ly,ly+5]:
                for j,a,b,c,e in buckets.get((other,ix,iy),()):
                    if max(x,a)>min(u,c) or max(y,b)>min(v,e):
                        continue
                    assert owner[j]==name,('short',name,owner[j],ly,other,x,y,u,v,a,b,c,e)
                    parent[find(idx)]=find(j)
            buckets[ly,ix,iy].append((idx,x,y,u,v))
    return idx

def wire(name,layer,x,y,u,v):
    half=12 if layer==50 else 16
    assert (layer in (50,70) and x==u and y<v) or (layer==60 and y==v and x!=u)
    box(name,layer,min(x,u)-half,y-half,max(x,u)+half,v+half)

def via(name,ly,x,y):
    if ly==50:
        box(name,50,x-12,y-27,x+12,y+27)
        box(name,55,x-12,y-16,x+12,y+16)
        box(name,60,x-23,y-16,x+23,y+16)
    else:
        box(name,60,x-27,y-16,x+27,y+16)
        box(name,65,x-16,y-16,x+16,y+16)
        box(name,70,x-16,y-27,x+16,y+27)

pdn=Counter()
for row in rows('rails.tsv'):
    name,ly=row['net'],row['layer']
    x,y,u,v=[int(row[k]) for k in ['x1','y1','x2','y2']]
    if ly in ('M5','M6','M7'):
        box(name,int(ly[1])*10,x,max(y,1097000),u,min(v,1111000))
        pdn[ly]+=1
    elif ly=='VIA' and (u-x,v-y)==(24,288):
        box(name,55,x,y,u,v)
        pdn['V5']+=1
    elif ly=='VIA' and (u-x,v-y)==(288,288):
        for sy in range(y+8,v,80):
            box(name,65,x,sy,u,sy+32)
            pdn['V6']+=1
for t in rows('pins.tsv'):
    name=t['net']
    x,y=int(t['x']),int(t['y'])
    pins[name].append((y,x,t['inst'],t['port'],box(name,50,x-12,y-42,x+12,y+42)))
assert len(pins)==3329 and sum(map(len,pins.values()))==6336
terminals=set()
cuts=Counter()
length=0
for t in rows('routes.tsv'):
    name=t['net']
    ends,path=routed.pop(name)
    x,u,c,lo,hi=[int(t[k]) for k in ('lane_x','link_x','spare_x','lower_y','upper_y')]
    (y0,x0,i0,p0,b0),(y1,x1,i1,p1,b1)=sorted(pins[name])
    assert (x,u,y0,y1)==(x0,x1,1098966,1109034)
    assert set(re.findall(r'\( (\S+) (\S+) \)',ends))=={(i0,p0),(i1,p1)}
    expect=f'( {x} {y0} )'
    if not lo:
        assert x==u
        wire(name,50,x,y0,x,y1)
    else:
        wire(name,50,x,y0,x,lo)
        via(name,50,x,lo)
        expect+=f' ( * {lo} ) VIA56'
        if c:
            vertical=70 if c%64==16 else 50
            jump='VIA67' if vertical==70 else 'VIA56'
            expect+=f' ( {c} * ) {jump} ( * {hi} ) {jump}'
            wire(name,60,x,lo,c,lo)
            via(name,vertical,c,lo)
            wire(name,vertical,c,lo,c,hi)
            via(name,vertical,c,hi)
            wire(name,60,c,hi,u,hi)
        else:
            wire(name,60,x,lo,u,lo)
        expect+=f' ( {u} * ) VIA56'
        via(name,50,u,hi or lo)
        wire(name,50,u,hi or lo,u,y1)
    assert path==expect+f' ( * {y1} )',(name,path,expect)
    length+=y1-y0+(abs(x-c)+abs(c-u) if c else abs(x-u))
    cuts.update(re.findall('VIA[56][67]',path))
    assert find(b0)==find(b1),('open',name)
    terminals.add(name)
assert not routed and len(terminals)==3007
assert len({find(i) for i,name in enumerate(owner) if name in terminals})==len(terminals)
assert sum(cuts.values())==plan['signal_vias']==7708 and length==plan['routed_nm']
gds=d/'channel.gds'
lay.write(str(gds))
info=dict(scope='Trial only. All 6,336 channel pins, M5/V5/M6/V6/M7 signals and power in a local window. '
                'No unselected routing, lower layers, cells or child interiors.',
          fixed_nets=len(terminals),endpoints=2*len(terminals),other_pins=322,unconnected_targets=0,shorts=0,
          unchanged_after_removing_fixed=True,total_length_nm=length,cuts=cuts,power_shapes=pdn,
          sha256={p.name:digest(p) for p in [d/'base.def',d/'routed.def',d/'short.odb',d/'routes.tsv',gds]})
(d/'connectivity.json').write_text(json.dumps(info,indent=2)+'\n')
print('LINK_GEOMETRY',len(terminals),length,cuts,pdn,flush=True)
