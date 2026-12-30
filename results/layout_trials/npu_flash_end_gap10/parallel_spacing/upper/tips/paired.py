"""Trace a pair of RC sensitivity probes over actual M4/M5 end metal.
The probes are not to be written to either delivery database.
"""
import csv,json,sys,bisect
from collections import defaultdict,Counter
from pathlib import Path
if not __debug__:raise ValueError("run without -O")
def read(p):return json.loads(p.read_text())
def probe(north,u2,j3,lower,save):
    rows=[]
    edit={}
    def name(raw,n,kind):
        assert raw.replace('\\','')==n and kind in ('CLOCK','SIGNAL'),(raw,n)
        value=dict(raw=raw,use=kind)
        assert edit.setdefault(n,value)==value
    with lower.open() as fp:
        for raw,n,g,m,t,a,u,v in csv.reader(fp,delimiter='\t'):
            name(raw,n,g)
            rows.append([raw,n,g,m,*map(int,(t,a,u,v))])
    assert len(rows)==513 and len(edit)==453
    for target in [u2,j3]:
        with (target/'full/ops.tsv').open() as fp:
            for raw,n,g,*_ in csv.reader(fp,delimiter='\t'):name(raw,n,g)
    def track(x,k): return x if k==40 else (x[1],x[0],x[3],x[2])
    def add(obj,point):
        n,k=obj['net'],obj['layer']
        a,t=point[::1 if k==40 else -1]
        if 'extension' in obj:
            u=obj['old_end']
            v=u+(1 if obj['side']=='right' else -1)*obj['extension']
            assert (u-a)*(v-u)>0 and t==obj['track']
            l,y,r,b=track(obj['box'],k)
            assert l<=min(u,v)<max(u,v)<=r
        else:
            if not obj['trim']:
                assert obj['reduced'] is None
                return
            l,y,r,b=track(obj['delta'],k)
            u,v=(l,r) if a>r else (r,l)
            assert abs(v-u)==obj['trim'] and (u-a)*(v-a)>0 and abs(u-a)>abs(v-a)
        assert y+12==t==b-12
        rows.append([edit[n]['raw'],n,edit[n]['use'],f'M{k//10}',t,a,u,v])
    ends={(o['net'],tuple(o['box'])):o for o in read(u2/'full/anchors.json')}
    assert len(ends)==3644
    for obj in read(north/'add2.json'):
        rec=ends.pop((obj['net'],tuple(obj['box'])))
        add(obj,rec['anchor'])
    assert not ends
    for obj in read(j3/'full/anchors.json'):add(obj,obj['anchor'])
    assert len(rows)==4187 and set(edit)=={x[1] for x in rows}
    merged={}
    for row in rows[513:]:
        key=tuple(row[:6]+[row[6]>row[5]])
        if key not in merged:merged[key]=row
        else:
            prev=merged[key]
            assert prev[7]==row[6],(prev,row)
            print('Sequential change at one end',prev,row[7])
            prev[7]=row[7]
    rows=rows[:513]+list(merged.values())
    # Verify base- and trial-side metal independently. Neither probe may span air,
    # land on a different named conductor or share space with another probe.
    regions=defaultdict(list)
    for raw,n,g,m,t,a,u,v in rows[513:]:
        regions[int(m[1:])*10,t].append((min(a,u,v),max(a,u,v),n,a,u,v))
    for k,ls in regions.items():
        ls.sort()
        for x,y in zip(ls,ls[1:]):assert x[1]<=y[0],(k,x,y)
    starts={k:[x[0] for x in ls] for k,ls in regions.items()}
    for i,p in enumerate((north/'upper.tsv',j3/'reload/upper.tsv')):
        metal=defaultdict(list)
        with p.open() as fp:
            for row in csv.reader(fp,delimiter='\t'):
                k=int(row[0])
                x,y,r,h=track(list(map(int,row[1:5])),k)
                key=(k,y+12)
                if key not in regions:continue
                seq=starts[key]
                for index in range(max(0,bisect.bisect_left(seq,x)-1),bisect.bisect_left(seq,r)):
                    seg=regions[key][index]
                    _,end,n,a,u,v=seg
                    if x>=end:continue
                    assert h-y==24
                    metal[key,seg].append((x,r,row[5]))
        for key,ls in regions.items():
            for seg in ls:
                l,r,n,a,u,v=seg
                tip=(u,v)[i]
                lo,hi=sorted([a,tip])
                span=lo
                for x,q,w in sorted(metal[key,seg]):
                    if x>=hi or q<=lo:continue
                    assert x>=lo or lo==a,(key,seg,x,q,w,i)
                    assert q<=hi or hi==a,(key,seg,x,q,w,i)
                    assert x<=span and w in (n,'.'),(key,seg,x,q,w,i)
                    span=max(span,q)
                assert span>=hi,(key,seg,span,hi,i)
        print('Validated',p,len(metal))
    counts=Counter()
    for raw,n,g,m,t,a,u,v in rows:
        counts[g]+=1
        counts['control']+=abs(u-a)
        counts['candidate']+=abs(v-a)
        counts[g+'_nm']+=abs(v-a)-abs(u-a)
    assert counts['candidate']-counts['control']==18276+130768+150
    table=dict(nets=len(edit),sites=len(rows),clock_nets=sum(x['use']=='CLOCK' for x in edit.values()),**counts)
    print(table)
    (save/'edits.json').write_text(json.dumps(dict(meta=table,edits=edit),indent=1)+'\n')
    with (save/'tips.tsv').open('w') as f:csv.writer(f,delimiter='\t',lineterminator='\n',quoting=csv.QUOTE_NONE).writerows(rows)
if __name__=='__main__':probe(*map(Path,sys.argv[1:]))

