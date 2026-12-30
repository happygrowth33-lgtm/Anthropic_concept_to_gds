"""Trace every original TT transition miss to a DEF net. Identify extra legal rows."""
from pathlib import Path
import re,sys,json,csv,collections
C=collections.Counter
root=Path(__file__).resolve().parent
def tech(files):
    size={}; outs=collections.defaultdict(set)
    for fn in files:
        block=None
        for line in open(fn):
            v=line.split()
            if not v:continue
            if v[0]=='MACRO': block=v[1]
            elif v[0]=='SIZE' and v[2]=='BY':size[block]=round(1000*float(v[1]))
            elif v[0]=='PIN':pin=v[1]
            elif v[0]=='DIRECTION' and v[1]=='OUTPUT':outs[block].add(pin)
    assert size['BUFx6f_ASAP7_75t_R']==540
    return size,outs
def survey(df,tt,techlef,ram):
    size,out=tech([techlef,ram])
    issues={v[2]:float(v[4]) for v in map(str.split,open(tt)) if v[:2]==['OVER','slew']}
    prior=list(csv.reader((root.parent/'measured/expanded.tsv').open(),delimiter='\t'))
    used={(int(v[5]),int(v[6])) for v in prior}
    remain=issues.keys()-{v[1] for v in prior}
    assert len(issues)==3133 and len(used)==len(prior)==2786 and len(remain)==347
    pos={};byrow=collections.defaultdict(list); found={}
    cell=re.compile(r'    - (\S+) (\S+) .*?\+ (?:FIXED|PLACED) \( (\d+) (\d+) \) (\S+)')
    connection=re.compile(r'\( (\S+) (\S+) \)')
    with open(df) as f:
        for l in f:
            if l.startswith('UNITS DISTANCE'):assert int(l.split()[3])==1000
            if l.startswith('COMPONENTS '):break
        for l in f:
            if l.startswith('END COMPONENTS'):break
            m=cell.match(l)
            if not m:continue
            name,master,x,y,o=m.groups();x=int(x);y=int(y)
            if name.startswith('FILLER_'):
                assert x%54==0 and y%270==0 and o in ('N','FS')
                right=x+size[master]
                if (x,y) in used:
                    used.remove((x,y)); x+=540
                assert right>=x
                if x<right:byrow[y,o].append((x,right))
            else:pos[name.replace('\\','')]=(x,y,master)
        assert not used
        ports={}; current=None
        for l in f:
            if l.startswith('PINS '): break
        for l in f:
            if l.startswith('END PINS'):break
            if l.startswith('    - '):current=l.split()[1] if 'DIRECTION INPUT ' in l else None
            if current and '+ FIXED (' in l:
                ports[current]=tuple(map(int,l.split()[3:5]))
                current=None
        for l in f:
            if l.startswith('NETS '):break
        tag=None
        for l in f:
            if l.startswith('END NETS'):break
            if l.startswith('    - '):
                tag=l.split()[1]; pins=[]
                if tag in ('VDD','VSS'):tag=None
            if tag is None: continue
            pins.extend(connection.findall(l.split('+')[0].replace('\\','')))
            if '+' not in l and ';' not in l:continue
            for n,p in pins:
                key=n+'/'+p
                if key not in remain:continue
                assert key not in found
                sources=[(s,pin) for s,pin in pins if s!='PIN' and pin in out[pos[s][2]]]
                sources.extend([('PIN',pin) for s,pin in pins if s=='PIN' and pin in ports])
                assert len(sources)==1,(key,tag,pins,sources)
                s,pout=sources[0]
                sx,sy,dm=(*ports[pout],'PRIMARY_IN') if s=='PIN' else pos[s];x,y,lm=pos[n]
                distance=abs(x-sx)+abs(y-sy)
                assert '+ USE SIGNAL' in l,(tag,l[:140])
                found[key]=dict(pin=key,net=tag,driver=s,source_pin=pout,source=dm,load=lm,sx=sx,sy=sy,x=x,y=y,terminals=len(pins),ports=sum(u[0]=='PIN' for u in pins),distance=distance,slew=issues[key])
            tag=None
    assert len(found)==len(remain),list(remain-found.keys())[:4]
    segs=[]
    for (y,o),items in sorted(byrow.items()):
        spans=[]
        for x,end in sorted(items):
            if spans and spans[-1][1]==x:spans[-1][1]=end
            else:spans.append([x,end])
        for x,right in spans:
            if right-x>=324:segs.append((x,right,y,o))
    return sorted(found.values(),key=lambda k:(-k['slew'],k['pin'])),segs
if __name__=='__main__':
    rows,spans=survey(*sys.argv[1:])
    dest=root/'uncovered.tsv'
    with dest.open('w') as f:
        w=csv.DictWriter(f,delimiter='\t',fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader();w.writerows(rows)
    print(len(rows),'sinks',len(set(u['net'] for u in rows)),'nets',len(spans),'spans',sum(max(0,(e-x-540)//54+1) for x,e,_,_ in spans),'slots')
    print(C((v['terminals'],v['ports'],v['source_pin'],v['pin'].split('/')[-1],v['distance']>=100000) for v in rows))
    print(C(v['source'] for v in rows))
