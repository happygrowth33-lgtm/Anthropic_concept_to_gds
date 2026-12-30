"""Write a single-layer routing sample at the actual strip origin and reopen it.
Only M4 drawings are present. No child internals, STA, fill, LVS or chip signoff.
"""
from pathlib import Path
import sys,json,csv,hashlib
import klayout.db as db

def read_tsv(path):
    with path.open() as f:return list(csv.DictReader(f,delimiter='\t'))

def box(a,b,c,d):
    return db.Box(4*a,4*b,4*c,4*d)

def main(root,phase):
    windows=root/'windows'
    input_dir=windows/'guarded' if phase=='guarded' else windows
    lines=read_tsv(input_dir/'routes.tsv')
    assert len(lines)==1425 and len(set(row['net'] for row in lines))==len(lines)
    targets={row['pin']:tuple(map(int,(row['left_edge_nm'],row['y_nm'],row['right_edge_nm']))) for row in lines}
    assert len(targets)==len(lines)
    shapes={}
    layout=db.Layout()
    layout.dbu=0.00025
    m4=layout.layer(40,0)
    trial=layout.create_cell('HBF_FACING_M4_TRIAL')
    wires=layout.create_cell('POINT_TO_POINT')
    trial.insert(db.CellInstArray(wires.cell_index(),db.Trans()))
    for pin,(left,y,right) in targets.items():
        assert (left,right)==(431052,432948)
        assert y%48==12
        rect=box(left,y-12,right,y+12)
        wires.shapes(m4).insert(rect)
        shapes[pin]=rect
    power=db.Region()
    pads=[]
    if phase in ('pdn','guarded'):
        assert (windows/'parent_m4.ok').is_file()
        pads=read_tsv(windows/'parent_m4.tsv')
        pdn=layout.create_cell('PARENT_M4_NEARBY')
        trial.insert(db.CellInstArray(pdn.cell_index(),db.Trans()))
        for row in pads:
            rect=box(*[int(row[k]) for k in ('x1','y1','x2','y2')])
            power.insert(rect)
            pdn.shapes(m4).insert(rect)
        power.merge()
    else:assert phase=='pins'
    file=windows/('hbf_facing_'+phase+'.gds')
    layout.write(str(file))
    again=db.Layout()
    again.read(str(file))
    assert again.dbu==0.00025 and again.top_cell().name=='HBF_FACING_M4_TRIAL'
    routes=db.Region(again.cell('POINT_TO_POINT').begin_shapes_rec(again.layer(40,0)))
    routes.merge()
    assert routes.size()==len(lines)
    actual=set(str(p.bbox()) for p in routes.each())
    assert actual==set(str(q) for q in shapes.values())
    spacing=routes.space_check(24*4).size()
    width=routes.width_check(24*4).size()
    assert spacing==width==0
    close=[]
    if pads:
        neighbor=power.sized(24*4-1)
        close=[pin for pin,b in shapes.items() if not (db.Region(b)&neighbor).is_empty()]
    y=sorted(t[1] for t in targets.values())
    stats=dict(scope='Isolated M4 strips at measured locations. No internal reroute or full-design DRC.',
               units='nm',connections=len(lines),signals_per_component=1,
               centerline_sum=len(lines)*1812,metal_length_per_net=1896,gap_per_net=1728,
               min_pitch=min(v-u for u,v in zip(y,y[1:])),width=24,
               width_lt_24=width,space_lt_24=spacing,
               parent_included=(phase in ('pdn','guarded')),parent_shapes=len(pads),parent_components=power.size(),
               parent_overlap_shapes=(routes&power).size(),parent_spacing_markers=routes.separation_check(power,24*4).size(),
               conservative_parent_conflicts=len(close),examples=close[:6],
               gds_sha256=hashlib.sha256(file.read_bytes()).hexdigest())
    (windows/('m4_'+phase+'.json')).write_text(json.dumps(stats,indent=2)+'\n')
    print('M4',phase,len(lines),'width',width,'space',spacing,'pads',len(pads),'possible conflicts',len(close))

if __name__=='__main__':
    main(Path(sys.argv[1]),sys.argv[2])
