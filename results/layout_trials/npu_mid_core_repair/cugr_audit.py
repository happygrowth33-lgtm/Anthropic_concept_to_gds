"""Inspect a completed CUGR guide file and the corresponding global congestion report."""
from collections import Counter,defaultdict
import sys,re,csv,hashlib,json,gzip,math,subprocess
from pathlib import Path

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def guide_check(path):
    ids=set();layers=Counter();count=0
    with path.open() as f:
        for header in f:
            name=header.rstrip('\n')
            assert name and name not in ids and not name.startswith('by_i[')
            ids.add(name)
            assert next(f).strip()=='('
            boxes=0
            for line in f:
                if line.strip()==')':break
                a,b,x,y,m=line.split()
                assert int(x)>int(a)>=0 and int(y)>int(b)>=0
                layers[m]+=1;boxes+=1
            else:raise ValueError('unterminated guide')
            assert boxes
            count+=boxes
    assert len(ids)==73836 and sum(layers.values())==count
    return dict(nets=len(ids),rectangles=count,layers=layers)

def run(root,prior,csv_path):
    dest=Path(__file__).resolve().parent/'cugr'
    dest.mkdir(exist_ok=True)
    subprocess.run(['sha256sum','-c','--quiet',str(root/'ok'),str(root/'inputs.sha256')],check=True)
    for name in ['macros.tsv','terminals.tsv']:assert sha(prior/name)==sha(root/name)
    text=(root/'route.log').read_text()
    assert 'fixed=2048 other=73836' in text and 'Routed nets: 73836' in text
    assert 'MID_CUGR_STATUS missing=0 congested=1' in text and 'finished 0 peak' in text and 'MID_MEASURED' in text
    assert re.findall(r'Start extra iteration (\d+)/10',text)==list(map(str,range(1,11)))
    assert 'adjustment=0.10 layers=M2-M7' in text
    guides=guide_check(root/'trial.guide')
    summary=text.split('CUGR congestion report:')[1].split('[INFO')[0]
    by_layer={}
    for line in summary.splitlines():
        v=line.split()
        if not v or not re.fullmatch(r'M\d|Total',v[0]):continue
        by_layer[v[0]]=dict(zip(['resource','wire','via','demand','usage_pct','wire_over','via_over','edge_max'],map(float,v[-8:]),strict=True))
    assert set(by_layer)=={f'M{x}' for x in range(1,8)}|{'Total'}
    for k in ['wire_over','via_over']:
        assert abs(sum(v[k] for l,v in by_layer.items() if l!='Total')-by_layer['Total'][k])<.05
    total=float(re.search(r'Total congestion:\s+([\d.]+)',text)[1])
    assert abs(by_layer['Total']['wire_over']+by_layer['Total']['via_over']-total)<.02
    zones=Counter();classes=Counter();families=Counter()
    with (root/'macros.tsv').open() as stream:
        macros=[(r['name'].replace('\\',''),*[int(r[k])/1000 for k in ('x1','y1','x2','y2')]) for r in csv.DictReader(stream,delimiter='\t')]
    assert len(macros)==5
    item=defaultdict(Counter);points=[]
    for raw in (root/'congestion.rpt').read_text().split('violation type: ')[1:]:
        x,y,u,v,layer=re.search(r'bbox = \(([\d.]+), ([\d.]+)\) - \(([\d.]+), ([\d.]+)\) on Layer (M\d)',raw).groups()
        cx,cy=(float(x)+float(u))/2,(float(y)+float(v))/2
        kind=re.search(r'congestion:\d+ \(([^)]+)\)',raw)[1]
        assert kind in ('vias','wires','wires + vias')
        item[layer][kind]+=1;classes[kind]+=1
        x0,y0=int(cx//5)*5,int(cy//5)*5
        zones[x0,y0]+=1
        nets=re.findall(r'net:(\S+)',raw.replace('\\',''))
        families.update({n.split('[')[0] for n in nets if '[' in n})
        def border(m):
            name,x1,y1,x2,y2=m
            if x1<=cx<=x2 and y1<=cy<=y2:return min(cx-x1,x2-cx,cy-y1,y2-cy)
            return math.hypot(max(0,x1-cx,cx-x2),max(0,y1-cy,cy-y2))
        near=min(macros,key=border)
        if border(near)<=2:item[layer]['near']+=1
        points.append([layer,kind,round(cx,4),round(cy,4),near[0],round(border(near),4),len(nets)])
    assert len(points)==sum(classes.values())==sum(zones.values())>0
    result=dict(scope='CUGR run at 10% adjustment. Counts are global congestion markers. Weighted overflows and detailed routing violations are separate metrics.',
                paths=guides,adjustment=0.10,fixed=2048,uncovered=0,congested=True,overflow=total,
                router_wire_um=int(re.search(r'GRT-0018\] Total wirelength: (\d+) um',text)[1]),
                layers=by_layer,markers=len(points),types=classes,marker_layers=item,
                near_block_2um=sum(k['near'] for k in item.values()),
                nearest_block_counts=Counter(row[4] for row in points if row[5]<=2),
                hotspots_5um=[[*k,v] for k,v in zones.most_common(12)],
                top_bus_mentions=families.most_common(12),ndr_demotions=int(re.search(r'soft-demoted (\d+) NDR',text)[1]),
                hashes={p:sha(root/p) for p in ['access.odb','trial.guide','macros.tsv','terminals.tsv','congestion.rpt','route.log']})
    (dest/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    for p in ['macros.tsv','route.log','congestion.rpt']:
        (dest/(p+'.gz')).write_bytes(gzip.compress((root/p).read_bytes(),mtime=0))
    with csv_path.open('w',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['금속층','전역 배선 혼잡 원인','중점 X (µm)','중점 Y (µm)','가장 가까운 블록','경계 거리 (µm)','표시된 신호망 수'])
        w.writerows(points)
    print('CUGR',guides,total,classes,result['near_block_2um'],result['hotspots_5um'][:4],result['top_bus_mentions'][:5])
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
