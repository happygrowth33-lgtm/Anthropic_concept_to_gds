"""Reconcile raw KLayout markers with OpenROAD-flow GDS deck results, by origin and rule."""
from collections import Counter, defaultdict
from pathlib import Path
import csv,gzip,json,re,sys
from xml.etree import ElementTree as ET

def scan(report,out):
    s=json.loads((report/'drc.json').read_text())
    assert s['rules_checked']>0 and sum(s['by_rule'].values())==s['violations']
    observed=defaultdict(Counter)
    hot=Counter()
    rows=[]
    num=r'-?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?'
    xy=re.compile('('+num+'),('+num+')')
    with gzip.open(report/'drc.lyrdb.gz','rb') as fin:
        for _,item in ET.iterparse(fin,events=('end',)):
            if item.tag!='item':continue
            assert item.findtext('cell')==s['top']
            rule=item.findtext('category').strip("'")
            origin=item.findtext('comment')
            observed[origin][rule]+=1
            if origin in ('wires','power'):
                value=item.findtext('values/value')
                pts=xy.findall(value)
                assert len(pts)>=2,value
                x,y=zip(*[(float(a),float(b)) for a,b in pts])
                xx,yy=(min(x)+max(x))/2,(min(y)+max(y))/2
                rows.append((origin,rule,round(xx,6),round(yy,6),value))
                hot[(origin,int(xx//10)*10,int(yy//10)*10)]+=1
            item.clear()
    # Latch-up uses a device count and does not produce one XML item per device.
    for src,rules in s['origin'].items():
        expect={k:n for k,n in rules.items() if k!='ACTIVE.LUP.1'}
        assert dict(observed[src])==expect,(src,observed[src],expect)
    assert set(observed)<=set(s['origin'])
    counts={k:sum(v.values()) for k,v in s['origin'].items()}
    assert sum(counts.values())==s['violations'] and counts.get('wires',0)==s['wires']
    out.mkdir(exist_ok=True,parents=True)
    with (out/'wire_power_markers.csv').open('w',newline='') as f:
        ww=csv.writer(f,lineterminator='\n');ww.writerow(['origin','rule','center_x_um','center_y_um','raw_shape'])
        ww.writerows(sorted(rows))
    summary={k:s[k] for k in ('top','rules_checked','windows','violations','origin')}
    summary.update(origin_counts=counts,raw_wires_reconciled=True,
                   busiest_10um_regions=[dict(origin=k[0],x_um=k[1],y_um=k[2],count=n) for k,n in hot.most_common(15)])
    (out/'gds_audit.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(s['top'],s['rules_checked'],s['windows'],counts,'wire/power locations',len(rows))
if __name__=='__main__':scan(Path(sys.argv[1]),Path(sys.argv[2]))
