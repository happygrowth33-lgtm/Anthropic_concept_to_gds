"""One upper-metal trial. Preserve clock and supply nets. Protect macro outlines."""
from pathlib import Path
from unittest.mock import patch
import json,sys,collections
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import plan
from fixed_clock import uses

MACROS=[(x,77760,x+158976,1099008) for x in (8640,168576,328320,488256)]
MACROS.extend([(5184,1108992,647136,1247232),(108432,1257984,543888,1344384)])
LIMIT=1346544
MARGIN=120

def clear(box):
    x,y,r,t=box
    if not(0<=x<r<=649728 and 1096000<=y<t<=LIMIT):return False
    return all(r<=a-MARGIN or x>=c+MARGIN or t<=b-MARGIN or y>=d+MARGIN for a,b,c,d in MACROS)

def main(parent,root,out):
    use=uses(parent)
    orig=plan.Span.editable
    load=plan.load
    index=plan.marker_index
    layer=0
    def upper_load(_,k):
        nonlocal layer
        layer=k
        return load(root/'upper.tsv',k)
    def allowed(z):
        if not orig(z) or use.get(z.net)!='SIGNAL':return False
        for v in (z.lo,z.hi):
            box=(v-105,z.track-12,v+105,z.track+12)
            if layer==50:box=tuple(box[i] for i in (1,0,3,2))
            if not clear(box):return False
        return True
    with patch.object(plan,'load',upper_load),patch.object(plan.Span,'editable',allowed),\
         patch.object(plan,'marker_index',lambda _,k:index(root/'upper.json',k)):
        changes=plan.solve(root,LIMIT)
    assert all(clear(m['box']) and use[m['net']]=='SIGNAL' for m in changes)
    print('UPPER',len(changes),len(set(m['net'] for m in changes)),sum(m['extension'] for m in changes),collections.Counter(m['layer'] for m in changes))
    with out.open('x') as f:json.dump(changes,f,indent=1)
if __name__=='__main__':main(*map(Path,sys.argv[1:]))
