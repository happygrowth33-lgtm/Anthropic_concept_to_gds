"""Make a local viewer using the DEF routing rectangles, measured RC and GDS power data."""
from collections import defaultdict
import csv
import gzip
import json
from pathlib import Path
import sys
from arrays import sha

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from verify_channel import verify, unescape, HIGH, LOW


def terminals(path,offset):
    pins={}
    with path.open() as src:
        for line in src:
            fields=line.split()
            if not fields or fields[0]!='PORT':continue
            _,name,_,layer,x,y,u,v=fields
            pins[name]=[layer,int(x),int(y)+offset-LOW,int(u),int(v)+offset-LOW]
    return pins


def data(geometry,choices,work):
    def measure(name):
        return json.loads((work/(name+'.json')).read_text())
    stream,pg,coverage,signals,arrays=map(measure,('stream','power','coverage','signals','arrays'))
    assert sha(geometry/'npu_channel_trial.def')==arrays['reduced_sha256']
    assert stream['def_sha256']==arrays['def_sha256']
    assert stream['sha256']==pg['gds_sha256']==coverage['gds_sha256']==signals['gds_sha256']
    assert coverage['windows']==5830 and coverage['markers']==0 and coverage['rules_checked']==266
    assert signals['signal_nets']==14346 and signals['opens']==signals['shorts']==0
    assert signals['external_ports']==11828 and signals['checked_terminals']==30453
    assert sum(pg['sites'].values())==397008 and sum(pg['cuts'].values())==33744120
    shapes={}
    verify(geometry,shapes)
    bynet=defaultdict(list)
    for layer,rects in shapes.items():
        for x,y,u,v,net in rects:
            bynet[net].append([layer,x,y-LOW,u,v-LOW])
    strip=terminals(geometry/'npu_strip.txt',0)
    flash=terminals(geometry/'npu_flash_end.txt',HIGH)
    with (geometry/'pairs.tsv').open() as f:
        pairs={unescape(r['net']):r for r in csv.DictReader(f,delimiter='\t')}
    with gzip.open(choices,'rt') as f:rows=list(csv.DictReader(f))
    assert len(rows)==len(bynet)==2230 and set(bynet)==set(pairs)=={r['net'] for r in rows}
    items=[]
    for row in rows:
        net=row['net']
        ends=pairs[net]
        pins=[strip[ends['from']],flash[ends['to']]]
        limits=[min(r[1] for r in bynet[net]+pins),max(r[3] for r in bynet[net]+pins)]
        rc=[float(row[variant+'_'+metric]) for metric in ['r_ohm','total_fF'] for variant in ['repair','select']]
        flag=row['select_changed']=='True'
        if flag:assert rc[0]>rc[1] and rc[2]>rc[3]
        items.append(dict(n=net,b=limits,r=bynet[net],p=pins,lo=ends['from'],hi=ends['to'],d=row['driver'],c=rc,f=flag))
    assert sum(n['f'] for n in items)==10
    items.sort(key=lambda v:(not v['f'],v['b'][0],v['n']))
    return dict(paths=items,pg=pg,coverage=coverage,signals=signals)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('requires assertions')
    geometry,choices,work,out=map(Path,sys.argv[1:])
    obj=data(geometry,choices,work)
    access=json.loads((work/'access.json').read_text())
    assert access['gds_sha256']==obj['pg']['gds_sha256']
    assert access['internal_terminals']==4460 and access['off_pin_shapes']==0
    raw=json.dumps(obj,separators=(',',':')).replace('<',r'\u003c')
    template=(HERE/'channel.html').read_text()
    assert template.count('/*DATA*/')==1
    out.write_text(template.replace('/*DATA*/',raw))
    print(len(obj['paths']),len(raw),sha(out))
