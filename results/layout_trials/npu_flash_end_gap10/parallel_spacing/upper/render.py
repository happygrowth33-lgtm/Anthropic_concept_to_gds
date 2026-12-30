"""Render a standalone view of actual upper GDS track footprints and all local flags."""
import json, sys, csv, hashlib
from pathlib import Path
from collections import Counter,defaultdict
HERE=Path(__file__).resolve().parent
def read(path):return json.loads(path.read_text())
def rows(path):
    with path.open() as f:return list(csv.DictReader(f))
def render(north,dest):
    measured=HERE/'measured'
    samples=[]
    report=read(measured/'summary.json')
    assert report['layout']=='6838c1aa9f5ea0f8'
    additions=read(north/'add2.json')
    for lay in (40,50):
        for v in sorted([x for x in additions if x['layer']==lay],key=lambda x:-x['extension'])[:3]:
            a,b=v['track'],v['old_end']
            x,y=(b,a) if lay==40 else (a,b)
            samples.append(dict(x=x,y=y,layer=lay,g='fix',a=v['net'],b='',d=v['extension'],geo=[]))
    for row in rows(measured/'remaining.csv'):
        layer=int(row['layer'][1])*10
        a=(int(row['track_a_nm'])+int(row['track_b_nm']))/2
        b=(int(row['tip_a_nm'])+int(row['tip_b_nm']))/2
        x,y=(b,a) if layer==40 else (a,b)
        g='power' if row['use_b']=='GROUND' else 'clock' if row['use_a']=='CLOCK' else 'signal'
        samples.append(dict(x=x,y=y,layer=layer,g=g,a=row['net_a'],b=row['net_b'],d=int(row['parallel_overlap_nm']),geo=[]))
    def flags(name):
        out=[]
        for rule,x,y,r,t in read(north/(name+'.json'))['markers']:
            out.append([int(rule[1])*10,x/4,y/4,r/4,t/4,rule])
        return out
    sets=list(map(flags,['upper','u1','u2']))
    assert [len(i) for i in sets]==[8802,398,62]
    view=defaultdict(list)
    for s in samples:
        tilt=s['layer']==40
        q=int(s['y'] if tilt else s['x'])
        for i in range(q-410,q+411):view[s['layer'],i].append(s)
    def put(l,x,y,r,t,n,k):
        for v in view.get((l,y+12 if l==40 else x+12),[]):
            if x>v['x']+405 or r<v['x']-405 or y>v['y']+405 or t<v['y']-405:continue
            color=4 if k=='add' else 3 if n in {'VDD','VSS'} else 1 if n==v['a'] else 2 if n==v['b'] else 5 if k!='route' else 0
            v['geo'].append([x,y,r,t,color])
    with (north/'upper.tsv').open() as f:
        for line in f:
            a,b,c,d,e,n,k=line.split()
            put(*map(int,[a,b,c,d,e]),n,k)
    for o in additions:put(o['layer'],*o['box'],o['net'],'add')
    assert all(s['geo'] for s in samples)
    for s in samples:
        sx,sy=s['x'],s['y']
        def close(flag):
            l,x,y,r,t,_=flag
            return l==s['layer'] and abs((x+r)/2-sx)<400 and abs((y+t)/2-sy)<400
        s['local']=[[f[1:] for f in flags if close(f)] for flags in sets]
        if s['g']=='fix':assert any(b[-1]==4 for b in s['geo'])
        else:assert len(s['local'][-1])>=2
    data=dict(id=report['layout'],sites=samples,maps=[[[l,(x+r)/2,(y+t)/2] for l,x,y,r,t,_ in flags] for flags in sets])
    body=(HERE/'review.html').read_text().replace('@@DATA@@',json.dumps(data,separators=(',',':')).replace('<','\\u003c'))
    dest.write_text(body)
    print(len(samples),Counter(s['g'] for s in samples),len(body))
if __name__=='__main__':render(*map(Path,sys.argv[1:]))
