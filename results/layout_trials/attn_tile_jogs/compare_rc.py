"""Check extracted point-to-point resistance and D_NET capacitance on all modified nets.

A dangling stub contributes capacitance, but its series resistance is outside
the path from one macro terminal to the other. No receiver load or driver
resistance is assumed. This is a routing comparison, not a delay estimate.
"""
from collections import defaultdict
from pathlib import Path
import re,sys,csv,statistics,json


def net_values(src,wanted):
    names={}
    data={}
    name=None
    mode=None
    count=0
    units=set()
    with src.open() as f:
        for line in f:
            if line.startswith(('*R_UNIT ','*C_UNIT ')):
                units.add(line.strip())
            if line.startswith('*NAME_MAP'):
                mode='map'
                continue
            if line.startswith('*D_NET'):
                _,key,cap=line.split()
                count+=1
                name=names.get(key)
                pins=[]
                edges=defaultdict(dict)
                mode=None
                continue
            if mode=='map' and line.startswith('*') and line[1].isdigit():
                key,s=line.split()
                plain=s.replace('\\','')
                if plain in wanted:names[key]=plain
            if name is None:continue
            if line.startswith('*I '):pins.append(line.split()[1])
            if line.startswith('*RES'):
                mode='res'
                continue
            if line.startswith('*END'):
                assert len(pins)==2 and name not in data,(name,pins)
                p,q=pins
                path={p:0}
                todo=[p]
                while todo:
                    a=todo.pop()
                    for b,r in edges[a].items():
                        if b not in path:
                            path[b]=path[a]+r
                            todo.append(b)
                # A tree gives each pair of terminals a unique series path.
                assert q in path and len(path)==len(edges) and sum(map(len,edges.values()))==2*(len(path)-1)
                assert path[q]>0 and float(cap)>0
                data[name]=(tuple(sorted(pins)),path[q],float(cap)*1000)
                mode=name=None
                continue
            if mode=='res' and line.strip():
                _,a,b,r=line.split()
                assert a!=b and b not in edges[a] and float(r)>=0
                edges[a][b]=edges[b][a]=float(r)
    assert units=={'*R_UNIT 1 OHM','*C_UNIT 1 PF'}
    assert data.keys()==wanted,(len(data),len(wanted))
    return count,data


def stats(x):
    return dict(min=round(min(x),6),median=round(statistics.median(x),6),
                mean=round(statistics.mean(x),6),max=round(max(x),6))


def run(folder):
    wanted={line.split()[0] for line in (folder/'plan.txt').read_text().splitlines()}
    assert len(wanted)==1264
    count,base=net_values(folder/'base.spef',wanted)
    new_count,change=net_values(folder/'repair.spef',wanted)
    assert count==new_count
    with (folder/'route_rc.csv').open('w',newline='') as fp:
        w=csv.writer(fp,lineterminator='\n')
        w.writerow(['net','old_r_ohm','new_r_ohm','old_cap_ff','new_cap_ff'])
        for k in sorted(base):
            p,r,c=base[k];q,s,d=change[k]
            assert p==q,(k,p,q)
            w.writerow([k,round(r,7),round(s,7),round(c,7),round(d,7)])
    result=dict(method='OpenRCX, rcx_patterns.rules corner 0, terminal path R and SPEF D_NET C; pin cap excluded',
                spef_nets=count,compared=len(base))
    for idx,key in [(1,'terminal_path_ohm'),(2,'net_total_fF')]:
        a=[base[k][idx] for k in base]
        b=[change[k][idx] for k in base]
        result[key]={'before':stats(a),'after':stats(b),'difference':stats([y-x for x,y in zip(a,b)]),
                     'increased':sum(x<y for x,y in zip(a,b)),'decreased':sum(x>y for x,y in zip(a,b))}
    (folder/'rc_check.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)

if __name__=='__main__':run(Path(sys.argv[1]))
