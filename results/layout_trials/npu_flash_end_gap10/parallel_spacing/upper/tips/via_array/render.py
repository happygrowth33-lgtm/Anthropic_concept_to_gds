"""Build a panel for each changed contact from the extracted GDS rectangles."""
from pathlib import Path
import json,sys
from verify import data,read
import csv
if not __debug__:
    raise RuntimeError('Use assertions')


def generate():
    ref=read('base.shapes.json')['samples']
    new=read('joint.shapes.json')['samples']
    markers={k:s['markers'][0][2] for k,s in read('base.json')['sites'].items()}
    extra=read('all.json')['sites']['_07712_']['markers']
    assert len(extra)==1 and extra[0][0]=='M1.S.6'
    markers['_07713_']=extra[0][2]
    conn=read('connect.json')
    assert conn['layout']=='29dfae2e076c7240' and conn['nets']==29585 and conn['clean']
    assert not conn['faults'] and conn['pins']==786781
    with (data/'locations.csv').open(encoding='utf-8-sig') as f:
        items=list(csv.reader(f))[1:]
    assert len(items)==len(markers)==53
    rows=[]
    for item in items:
        net,cell,kind,orient,xx,tt,yy,method,pre,post,rule,left=item
        x,y,tx=map(int,(xx,yy,tt))
        assert net in markers and left=='0'
        def rect(a,b,c,d):
            return (a/4-x,b/4-y,c/4-x,d/4-y)
        def one(s,center):
            shapes={}
            for layer in ('M1','M2','V2','V1'):
                boxes=[rect(*r) for r in s[net][layer]]
                shapes[layer]=[t for t in boxes if t[0]<79 and t[2]>-79 and t[1]<65 and t[3]>-65]
            assert (center-9,-9,center+9,9) in shapes['V1']
            return shapes
        rows.append(dict(net=net,cell=cell,kind=kind,orient=orient,x=x,y=y,tx=tx,method=method,pre=pre,post=post,
                         rule=rule,box=rect(*markers[net]),a=one(ref,0),b=one(new,tx-x)))
    doc=(Path(__file__).resolve().parent/'template.html').read_text()
    return doc.replace('@@data@@',json.dumps(rows,ensure_ascii=False,separators=(',',':')))


if __name__=='__main__':
    Path(sys.argv[1]).write_text(generate())
