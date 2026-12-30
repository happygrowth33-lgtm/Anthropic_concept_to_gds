from pathlib import Path
import sys,json
from solve import uses,clear
from collections import Counter

def main(base,plan,full):
    meta=uses(base)
    raw={}
    seen=False
    for l in base.open():
        if l.startswith("NETS "):seen=True
        if seen and l.startswith("    - "):
            key=l.split()[1]
            raw[key.replace("\\","")]=key
    rows=json.load(open(full/"anchors.json"))
    assert len(rows)==3644 and len({m["net"] for m in rows})==2445
    def key(v):return (v['net'],v['layer'],*v['box'])
    assert Counter(map(key,rows))==Counter(map(key,json.load(plan.open())))
    with (full/'ops.tsv').open('x') as fp:
        for v in rows:
            n=v["net"]
            assert meta[n]=='SIGNAL' and clear(v['box']) and v['distance']<=91
            a,b=v["anchor"]
            x,y,u,w=v['box']
            print(raw[n],n,meta[n],'append','M%d'%(v['layer']//10),a,b,'patch',x-a,y-b,u-a,w-b,sep='\t',file=fp)
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
