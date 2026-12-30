"""Recheck 3 x 44 windows against the two inputs in the local flash coordinate system."""
from collections import Counter
from decimal import Decimal
from pathlib import Path
import csv, hashlib, json, re, sys

if not __debug__:
    raise RuntimeError("checks required")

tags = ('combined', 'isolated', 'parent')
bands = {'seam':(-3600,3200),'north':(1341400,1346545)}
number = r'(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)'
pair = re.compile(number+','+number)

def load(p):
    return json.loads(p.read_bytes())

def sha(data):
    return hashlib.sha256(data).hexdigest()

def dbu(s):
    value = Decimal(s)*4000
    assert value == int(value), s
    return int(value)

def translate(box, dy):
    a,b,c,d = box
    return (a,b-dy,c,d-dy)

def marker(entry, dy):
    rule,origin,box,text = entry
    def sub(m):
        return f'{dbu(m[1])},{dbu(m[2])-dy}'
    geometry, count = pair.subn(sub, text)
    assert count>=2 and text.count(',')==count and text.startswith(('edge:','edge-pair:','polygon:')),text
    return (rule,translate(box,dy),geometry)

def compact(counts):
    out = Counter()
    for (rule,box,_),n in counts.items():
        out[rule,box] += n
    return out

def diff(m,f,p):
    union = f | p
    return m-union,union-m

def control():
    a = ['rule','cells',[0,0,100,100],'edge: (0,0;0.025,0.025)']
    b = ['rule','power',[0,26395392,100,26395492],'edge: (0,6598.848;0.025,6598.873)']
    c = b[:3]+['edge: (0,6598.84825;0.025,6598.873)']
    m,f,x = [Counter([marker(a,0)]),Counter([marker(b,26395392)]),Counter([marker(c,26395392)])]
    assert m==f and compact(m)==compact(x) and m!=x
    assert diff(m,f,m)==(Counter(),Counter()) and diff(x,m,f)==(x,m)
    assert diff(m+m,f,f)==(m,Counter())

def run(folder, out):
    control()
    out.mkdir(parents=True,exist_ok=True)
    meta = load(folder/'crop.json')
    joined = load(folder/'joined.json')
    assert meta['joined']==joined['sha256'] and meta['source_flash']==joined['source_flash']
    assert meta['offset_nm']==6598848 and meta['whole_elements']
    assert meta['cropped_bands_nm']==[['-inf',5500],[1339000,'+inf']]
    configs = [load(folder/t/'checks.json') for t in tags]
    files = [f'{band}-{i:02d}.json' for band in bands for i in range(22)]
    for t,h in zip(tags,configs):
        assert h['tag']==t and h['input_sha256']==(joined['source_parent'] if t=='parent' else meta[t])
        assert h['offset_dbu']==(0 if t=='isolated' else meta['offset_nm']*4)
        assert h['halo_nm']==2000 and h['dbu_nm']==.25
        assert not h['latchup'] and not h['full_drc'] and not h['approved']
        assert h['rules']==configs[0]['rules'] and len(set(h['rules']))==265
        assert h['code']==configs[0]['code'] and [k for k,_ in h['order']]==files
    rows,delta,areas,rule_rows = [],[],[],[]
    metrics = {}
    for band, (lo,hi) in bands.items():
        counts = Counter()
        rules = [Counter() for _ in tags]
        origins = [Counter() for _ in tags]
        for i in range(22):
            file = f'{band}-{i:02d}.json'
            box = (2598912*i//22,lo*4,2598912*(i+1)//22+(i==21),hi*4)
            markers,metal = [],[]
            for j,(t,h) in enumerate(zip(tags,configs)):
                data = (folder/t/file).read_bytes()
                assert sha(data)==dict(h['order'])[file],file
                row = json.loads(data)
                dy = h['offset_dbu']
                assert (row['label'],row['index'],translate(row['bbox'],dy))==(band,i,box)
                assert all(k[0] in h['rules'] for k in row['markers'])
                markers.append(Counter(marker(k,dy) for k in row['markers']))
                rules[j].update(k[0] for k in row['markers'])
                origins[j].update(k[1] for k in row['markers'])
                assert len(row['areas'])==9
                metal.append(row['areas'])
            added,removed = diff(*markers)
            plus,minus = diff(*map(compact,markers))
            stats = dict(zip(tags,[m.total() for m in markers]))
            stats.update(added=added.total(),removed=removed.total(),bbox_added=plus.total(),bbox_removed=minus.total())
            rows.append([band,i,*box,*stats.values()])
            counts.update(stats)
            for kind,change in [('added',added),('removed',removed)]:
                for (rule,bbox,shape),n in sorted(change.items()):
                    delta.append([band,i,kind,n,rule,*bbox,shape])
            for j,(m,f,p) in enumerate(zip(*metal),1):
                assert max(f,p) <= m <= f+p, (file,j,m,f,p)
                if j<=3:
                    assert m==f and not p,(file,j)
                if j==9:
                    assert m==p and not f,(file,j)
                areas.append([band,i,f'M{j}',m,f,p,f+p-m])
        for rule in sorted(set().union(*rules)):
            rule_rows.append([band,rule,*(c[rule] for c in rules)])
        metrics[band]=dict(windows=22,local_y_nm=[lo,hi],**counts,origins=dict(zip(tags,origins)))
    fields=['band','index','xl','yl','xh','yh']
    def write(name,head,items):
        with (out/name).open('w',newline='') as fp:
            w=csv.writer(fp)
            w.writerow(head);w.writerows(items)
    write('windows.csv',fields+list(stats),rows)
    write('changes.csv',['band','index','change','copies','rule',*fields[2:],'geometry_dbu'],delta)
    write('rules.csv',['band','rule',*tags],rule_rows)
    write('metal.csv',['band','index','layer',*tags,'sum_inputs_minus_combined_dbu2'],areas)
    summary=dict(gds=joined['sha256'],rule_count=265,dbu_nm=.25,halo_nm=2000,offset_nm=meta['offset_nm'],
        windows_each=44,verified_inputs=132,metal_areas_checked=len(areas),bands=metrics,added=sum(x['added'] for x in metrics.values()),
        removed=sum(x['removed'] for x in metrics.values()),checked_one_dbu_control=True,
        reference='max multiplicity of isolated and parent per rule, bounding box and reported geometry; origin excluded',
        full_drc=False,latchup=False,approved=False)
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print('COMPARED',metrics)

if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
