"""Verify the combined upper routing and its compact data for review."""
from solve import *
from overlay_top import shape
from collections import Counter
import csv,hashlib,shutil
if not __debug__: raise RuntimeError("Assertions required")
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def read(p):return json.loads(p.read_text())
def compare_stream(before,after,changes):
    with before.open("rb") as f, after.open("rb") as g:
        n=before.stat().st_size-8
        while n:
            block=f.read(min(1048576,n))
            assert block and block==g.read(len(block))
            n-=len(block)
        for rec in changes:
            rect=shape(rec)
            assert g.read(len(rect))==rect
        assert f.read()==g.read()==b'\0\4\7\0\0\4\4\0'
def main(c3,north,dest):
    combined=north/'combined'
    full=combined/'full'
    c3def=c3/'full/6_final.def'
    assert sha(combined/'odb/6_final.def')==sha(full/'6_final.def')
    changes=read(north/'add2.json')
    use=uses(c3def)
    assert len(changes)==3644 and all(clear(m['box']) and use[m['net']]=='SIGNAL' for m in changes)
    compare_stream(c3/'full/6_final.gds',full/'6_final.gds',changes)
    assert sha(combined/'reload/upper.gds')==sha(north/'u2.gds')
    assert sha(full/'6_final.gds')==read(combined/'reload/source.json')['sha']
    before=read(c3/'test/connect.json')
    after=read(combined/'test/connect.json')
    assert after['clean'] and after['wires']-before['wires']==3644
    for k in ['top','instances','pins','nets','ports','macros','pieces_vss','pieces_vdd','vias_without_metal',
            'pins_on_constants','wires_with_another_name','crumbs','longest_crumb_um','crumbs_at','faults','clean']:
        assert before[k]==after[k],k
    states=[read(north/(s+'.json')) for s in ('upper','u1','u2')]
    assert all(set(s['rules'])==set(states[0]['rules']) and len(s['rules'])==20 and s['windows']==198 for s in states)
    counts=[len(s['markers']) for s in states]
    assert counts==[8802,398,62]
    bags=[Counter(map(tuple,state['markers'])) for state in states]
    delta=sum((bags[-1]-bags[0]).values())
    visits=[]
    for row in (north/'refine.log').read_text().splitlines():
        if row.startswith('REVIEW '):
            _,layer,gap,left,right,a,b,u,l,x,y=row.split()
            assert use[left]==x and use[right]==y
            visits.append((f'M{int(layer)//10}',left,right,x,y,gap,a,b,u,l))
    groups=Counter(' / '.join(k[3:5]) for k in visits)
    assert groups=={'SIGNAL / SIGNAL':19,'CLOCK / CLOCK':11,'CLOCK / GROUND':1}
    assert len(visits)==31
    with (dest/'remaining.csv').open('w') as f:
        wr=csv.writer(f,lineterminator='\n')
        wr.writerow(['layer','net_a','net_b','use_a','use_b','parallel_overlap_nm','track_a_nm','track_b_nm','tip_a_nm','tip_b_nm'])
        wr.writerows(visits)
    with (dest/'upper.csv').open('w') as f:
        wr=csv.writer(f,lineterminator='\n')
        wr.writerow(['net','layer','extra_nm','x1_nm','y1_nm','x2_nm','y2_nm','side'])
        for m in changes:wr.writerow([m['net'],f"M{m['layer']//10}",m['extension'],*m['box'],m['side']])
    traces=[('upper',north/'upper.gds'),('u1',north/'u1.gds'),('u2',north/'u2.gds')]
    obj=dict(approved=False,source=before['layout'],layout=after['layout'],
             source_gds=sha(c3/'full/6_final.gds'),gds=sha(full/'6_final.gds'),database=sha(combined/'odb/6_final.odb'),
             gate_netlist=sha(combined/'odb/6_final.v'),design_def=sha(full/'6_final.def'),cells=after['instances'],
             nets=after['nets'],pins=after['pins'],clean=after['clean'],crumbs=after['crumbs_at'],windows=198,limit_nm=1096000,
             rules=states[0]['rules'],markers=counts,new_coordinates=delta,by_rule=[dict(Counter(k[0] for k in s['markers'])) for s in states],
             rectangles=len(changes),added_nm=sum(m['extension'] for m in changes),by_layer=dict(Counter(m['layer'] for m in changes)),
             signals=len(set(m['net'] for m in changes)),clocks=0,macro_keepout_nm=MARGIN,unresolved_pairs=dict(groups),
             strips={name:sha(p) for name,p in traces},full_drc=False,combined_sta=False)
    for p in [north/'source.json',north/'u2.json',north/'refine.log',north/'u2.log',combined/'test/connect.json']:
        shutil.copyfile(p,dest/p.name)
    (dest/'summary.json').write_text(json.dumps(obj,indent=2)+'\n')
    print('Combined',obj['layout'],obj['signals'],obj['added_nm'],counts,'new markers by rule+box',delta,'connected',obj['clean'])
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
