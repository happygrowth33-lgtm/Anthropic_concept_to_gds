"""Find common logic between the recorded setup launch flops and failing endpoints.
Structural reachability alone does not identify the worst delay arc.
"""
import re,sys,gzip,json
from collections import Counter,defaultdict
from pathlib import Path
from functools import lru_cache
if not __debug__:raise RuntimeError('use assertions')
startpoints=['u_wr.u_pln.op[1]$_SDFFCE_PP0P_','u_wr.u_ld.u_enc0.o_valid$_DFF_PN0_','u_wr.u_ld.u_enc1.d1[58]$_DFFE_PP_']
def inspect(src,log,out):
    ports={}
    selected=defaultdict(set)
    worst={}
    with gzip.open(log,'rt') as f:
        for line in f:
            if not line.startswith('CONTROL_PATH SS block max '):continue
            _,_,_,_,slack,a,b=line.split()
            driver=a.split('/')[0]
            if driver in startpoints and float(slack)<0:
                selected[driver].add(b)
                ports[driver]=a.split('/')[1]
                worst[driver]=min(float(slack),worst.get(driver,0))
    assert len(selected[startpoints[1]])==938
    targets={p.split('/')[0] for items in selected.values() for p in items}
    pinned={}
    comb={}
    fan=Counter()
    header=re.compile(r' (\w+)_ASAP7_75t_R (\S+) +\(')
    pin=re.compile(r'\.(\w+)\(([^)]+)\)')
    with src.open() as f:
        for l in f:
            m=header.match(l)
            if not m:continue
            kind,name=m.groups()
            while not l.rstrip().endswith(';'):l+=next(f)
            name=name.lstrip('\\')
            a={k:v.strip().lstrip('\\') for k,v in pin.findall(l)}
            if name in targets or name in ports:pinned[name]=a
            if kind.startswith(('ICG','DFF')):continue
            outputs=[a.pop(port) for port in ['Y','SN','CON'] if port in a]
            if not outputs:continue
            for output in outputs:
                assert output not in comb
                comb[output]=name,kind,tuple(a.values())
            fan.update(a.values())
    assert set(ports)|targets==set(pinned)
    data={}
    picks=set()
    for start in startpoints:
        root=pinned[start][ports[start]]
        @lru_cache(None)
        def collect(k):
            if k==root:return frozenset([root])
            if k not in comb:return frozenset()
            prev=[v for p in comb[k][2] if (v:=collect(p))]
            a=frozenset.intersection(*prev) if prev else frozenset()
            return a|frozenset([k]) if a else a
        impact=Counter()
        for dest in selected[start]:
            s,p=dest.split('/')
            path=collect(pinned[s][p])
            assert path,dest
            impact.update(path)
        impact.pop(root)
        order=sorted(impact,key=lambda k:(-impact[k],k))
        rows=[dict(instance=comb[k][0],model=comb[k][1],net=k,through=impact[k],
                   comb_loads=fan[k],depth=len(collect(k))-1) for k in order]
        data[start]=dict(start=root,slack_ps=worst[start],negative=len(selected[start]),signals=rows)
        print(start,root,len(selected[start]),len(rows))
        for obj in rows[:13]:
            print(obj['instance'],obj['model'],obj['through'],obj['comb_loads'],obj['depth'])
        for obj in rows:
            if obj['through']>=min(len(selected[start]),max(4,len(selected[start])//7)) and obj['depth']<=19 and obj['model'].startswith(('OR','BUF','INV','AND','AO','MAJ')):
                picks.add(obj['instance'])
        collect.cache_clear()
    picks.update('_066928_ _066929_ _066933_ _060648_ place24999 place24998 _064016_ _064019_ _064020_ _064035_ _065708_ _065720_ _066290_ _066617_ _066618_ _066668_ _066669_'.split())
    assert len(picks)<220
    (out/'cone.json').write_text(json.dumps(data,indent=1)+'\n')
    (out/'pick.txt').write_text(''.join(n+'\n' for n in sorted(picks)))
    print('picked',len(picks))
if __name__=='__main__':inspect(*map(Path,sys.argv[1:]))
