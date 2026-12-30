"""Separate the router's per-layer overflow from the coordinate markers."""
from collections import Counter
from pathlib import Path
import re,csv,json,sys,hashlib

def analyze(directory):
    raw=(directory/'flow.log').read_text(errors='replace')
    part=raw.rsplit('Final congestion report:',1)[-1].split('[INFO',1)[0]
    layers={key:int(value) for key,value in re.findall(r'^(M[1-7]|Total)\s+.*?/\s+\d+\s+/\s+(\d+)\s*$',part,re.M)}
    assert sum(layers[k] for k in layers if k!='Total')==layers['Total']
    reports=directory/'reports/asap7/npu_mid_core/base'
    info={}
    for suffix in ['-5','-10','-15','-20','-25','-30','']:
        path=reports/('congestion'+suffix+'.rpt')
        count=Counter()
        area=Counter()
        touched=Counter()
        by=Counter()
        nets=Counter()
        worst={}
        with path.open() as f:
            for line in f:
                assert line.startswith('violation type:'),line[:45]
                direction=line.split()[2]
                sources=next(f).split()[1:]
                data=list(map(int,re.findall(r'\d+',next(f))))
                capacity,demand,excess=data
                box=list(map(float,re.findall(r'\d+\.\d+',next(f))))
                x=(box[0]+box[2])/2
                y=(box[1]+box[3])/2
                assert capacity+excess==demand and excess>0
                count[direction]+=1
                area['x<244' if x<244 else 'x>=244']+=1
                area['y<32' if y<32 else 'y>=100' if y>=100 else 'middle']+=1
                if excess>worst.get('excess',0):worst=dict(box=box,excess=excess,capacity=capacity,usage=demand)
                if not suffix:
                    group=[re.sub(r'\[.*|[0-9]+$','',s.removeprefix('net:')).strip('_') or 'anonymous' for s in sources]
                    touched.update(set(group))
                    by[(int(x//40)*40,int(y//30)*30)]+=1
                    nets.update(group)
        metrics=dict(markers=sum(count.values()),directions=count,regions=area,peak=worst)
        if not suffix:
            metrics.update(bins_40x30_um=[dict(x=x,y=y,markers=n) for (x,y),n in by.most_common(12)],
                           markers_touching_family=dict(touched.most_common(15)),source_mentions=dict(nets.most_common(15)))
        info[suffix[1:] or 'final']=metrics
    return dict(run=directory.name,per_layer_total_overflow=layers,markers=info,
                scope='Each two-dimensional report marker can have multiple sources. These are not DRC counts. The final per-layer overflow comes from the independent 3D router report.')

if __name__=='__main__':
    result=analyze(Path(sys.argv[1]))
    Path(sys.argv[2]).write_text(json.dumps(result,indent=2)+'\n')
    print(result['per_layer_total_overflow'])
    print([(k,r['markers']) for k,r in result['markers'].items()])
    print(str(result['markers']['final'])[:620])
