"""Compare OpenROAD marker reports and sampled layer capacities after HBF repair."""
import collections,csv,gzip,json,re
from pathlib import Path
root = Path(__file__).resolve().parent / "measured"
def load(stage):
    with gzip.open(root / f'congestion{stage}.rpt.gz', 'rt') as f:
        text = f.read()
    rows = []
    for data in text.split('violation type: ')[1:]:
        direction = data.split(' ',1)[0]
        assert direction in ('Horizontal','Vertical')
        cap, use, gap = map(int,re.search(r'capacity:(\d+) usage:(\d+) congestion:(\d+)',data).groups())
        assert use-cap==gap and gap>0
        x1,y1,x2,y2 = map(float,re.search(r'bbox = \(([\d.]+), ([\d.]+)\) - \(([\d.]+), ([\d.]+)\)',data).groups())
        rows.append(dict(x_um=round((x1+x2)/2,4),y_um=round((y1+y2)/2,4),direction=direction,capacity=cap,usage=use,overflow=gap))
    assert len(rows)==text.count('violation type: ')
    return rows

def total(rows):
    return dict(markers=len(rows),overflow=sum(x['overflow'] for x in rows),
                horizontal=sum(x['direction']=='Horizontal' for x in rows),
                vertical=sum(x['direction']=='Vertical' for x in rows))

def main():
    log=(root/'verify.log').read_text()
    assert re.search('^PLACEMENT_OK$',log,re.M)
    macros=[]
    for line in log.splitlines():
        if not line.startswith('MACRO '): continue
        _,master,inst,x0,y0,x1,y1,o=line.split()
        macros.append(dict(master=master,instance=inst.replace('\\',''),bbox_um=[int(u)/1000 for u in (x0,y0,x1,y1)],orientation=o))
    die=[int(x)/1000 for x in re.search(r'^DIE (.*) 1000$',log,re.M)[1].split()]
    inst,nets,pins=map(int,re.search(r'^COUNTS instances (\d+) nets (\d+) terminals (\d+)$',log,re.M).groups())
    left,right=sorted([x['bbox_um'] for x in macros if '.col[0]' in x['instance'] and x['master']=='ram2p_2048x128'])
    assert left[1::2]==right[1::2] and left[2]<right[0]
    steps=['','_post_repair_design','_post_repair_timing',*(f'_hbf_dat_{i}' for i in range(1,5))]
    summaries=[]
    timing=re.findall(r'again, (.*): (\d+) slews over the limit, set-up (-?\d+\.\d+), hold (-?\d+\.\d+)',(root/'route_stages.log').read_text())
    assert len(timing)==len(steps)-2
    for i,s in enumerate(steps):
        rows=load(s)
        stage={'report':'congestion'+s+'.rpt',**total(rows)}
        if i>=2:
            what,errors,setup,hold=timing[i-2]
            stage.update(step=what,slew=int(errors),setup_ps=float(setup),hold_ps=float(hold))
        summaries.append(stage)
    cells=[list(map(float,l.split()[1:])) for l in (root/'grid.log').read_text().splitlines() if l.startswith('CELL ')]
    assert len(rows)==len(cells)==len(set(tuple(c[1:3]) for c in cells))
    metal=[f'M{m}' for m in range(2,8)]
    zones=collections.defaultdict(list)
    for idx,(row,cell) in enumerate(zip(rows,cells)):
        num,col,line,*pairs=cell
        x,y=row['x_um'],row['y_um']
        assert num==idx and len(pairs)==12 and abs(x-(col+.5)*.57)<1e-5 and abs(y-(line+.5)*.57)<1e-5
        region='other'
        if left[1]<=y<left[3]:
            if left[0]<=x<left[2]:region='left'
            elif left[2]<=x<right[0]:region='gap'
            elif right[0]<=x<right[2]:region='right'
        row['region']=region
        for layer,cap,use in zip(metal,pairs[::2],pairs[1::2]):
            row[layer]=int(max(use-cap,0))
        row['grid_overflow']=sum(row[k] for k in metal)
        row['report_minus_grid']=row['overflow']-row['grid_overflow']
        zones[region].append(row)
    def by_layer(items):
        return {k:sum(r[k] for r in items) for k in metal}
    out=dict(die_um=die,instances=inst,nets=nets,terminals=pins,placement_checked=True,macros=macros,
             stages=summaries,channel_width_um=round(right[0]-left[2],3),
             by_location={k:{**total(v),'grid':by_layer(v)} for k,v in sorted(zones.items())},
             grid_at_reported_cells=by_layer(rows),
             mismatch=[r for r in rows if r['report_minus_grid']])
    (root/'summary.json').write_text(json.dumps(out,indent=2)+'\n')
    with (root/'cells.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
    print(out['by_location'])
    print('Marker to grid differences',len(out['mismatch']))
if __name__=='__main__':main()
