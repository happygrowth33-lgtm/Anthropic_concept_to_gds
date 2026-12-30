"""Check the mid-core routing input without relying on a previous guide file."""
from pathlib import Path
import sys,csv,json,hashlib,re

def check(directory,report,metrics):
    with (directory/'terminals.tsv').open() as f:
        pins=list(csv.DictReader(f,delimiter='\t'))
    with (directory/'macros.tsv').open() as f:
        macs=list(csv.DictReader(f,delimiter='\t'))
    t={row['port']:row for row in pins}
    assert len(t)==len(pins)==10897
    assert (directory/'route.log').read_text().startswith('MID_INPUT instances=74178 guides=0 pins=10897\n')
    assert len(macs)==5
    assert sum(m['macro']=='swiglu_lane' for m in macs)==4
    refs={name:sig for sig,name in (row.split() for row in (directory/'source.sha256').read_text().splitlines())}
    by=0
    for i in range(2048):
        a,b=t[f'by_i[{i}]'],t[f'by_o[{i}]']
        assert a['layer']==b['layer']=='M7'
        assert int(a['y2'])==134784 and int(b['y1'])==0
        by+=int(a['x1']==b['x1'] and a['x2']==b['x2'])
    assert by==2048
    y=[t[f'r_data[{i}]'] for i in range(3712)]
    assert all(p['layer']=='M5' for p in y)
    top=[p for p in y if int(p['y2'])==134784]
    bottom=[p for p in y if int(p['y1'])==0]
    assert len(top)==len(bottom)==1856
    def above(p):
        x=int(p['x1'])+12
        return any(int(m['x1'])<=x<int(m['x2']) for m in macs if m['macro']=='swiglu_lane')
    above_count=sum(map(above,top))
    final=json.loads(metrics.read_text())['markers']['final']
    stats=dict(checkpoints=refs,placed_macros=macs,source_guides=0,signals=len(t),
        column_aligned_bypass_pairs=by,by_layer='M7',
        data_top=len(top),data_bottom=len(bottom),data_layer='M5',data_top_above_lane=above_count,
        clearance_above_lanes_nm=134784-max(int(m['y2']) for m in macs if m['macro']=='swiglu_lane'),
        initial_r_data_markers=final['markers_touching_family']['r_data'],
        initial_reported_markers=final['markers'],
        scope='Pin alignment only. Buffers, obstacles and the route taken by each wire still matter.')
    report.write_text(json.dumps(stats,indent=2)+'\n')
    print('Aligned',by,'data pins above lane footprints',above_count,'top gap',stats['clearance_above_lanes_nm'])
if __name__=='__main__':
    check(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]))
