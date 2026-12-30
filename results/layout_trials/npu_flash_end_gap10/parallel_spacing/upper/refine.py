"""Recheck unresolved marker pairs at each tip independently of the far end."""
from solve import *
def refine(parent,root,initial,report,out,extra_clocks=frozenset()):
    use=uses(parent)
    orig=plan.Span.editable
    edits=json.loads(initial.read_text())
    changes=[]
    for layer in (40,50):
        lines=plan.load(root/'upper.tsv',layer)
        for v in edits:
            if v['layer']!=layer:continue
            z,=[z for z in lines[v['track']] if (z.lo,z.hi)==tuple(v['old']) and z.net==v['net']]
            if v['side']=='left':z.l-=v['extension']
            else:z.r+=v['extension']
        hits=plan.marker_index(report,layer)
        pending=[(a,b) for a,b in plan.pairs(lines,layer,LIMIT) if plan.matching(a,b,layer,hits)]
        print('PROBE',layer,len(pending),flush=True)
        def permitted(z):
            return (orig(z) and use.get(z.net)=='SIGNAL') or z.net in extra_clocks
        def rect(y,l,r):
            b=[l,y-12,r,y+12]
            return b if layer==40 else [b[i] for i in (1,0,3,2)]
        for turn in range(3):
            count=0
            for a,b in pending:
                if not plan.bad(a,b):continue
                def active(z):
                    if not permitted(z):return False
                    if z is a:return clear(rect(z.track,max(z.lo,z.hi-44),min(z.hi+105,LIMIT if layer==50 else 649728)))
                    if z is b:return clear(rect(z.track,max(0,z.lo-105),min(z.hi,z.lo+44)))
                    raise ValueError
                with patch.object(plan.Span,'editable',active):
                    count+=plan.choose(a,b,lines,layer,LIMIT)
            pending=[(a,b) for a,b in pending if plan.bad(a,b)]
            print('PASS',layer,turn,count,len(pending),flush=True)
            if not count or not pending:break
        for a,b in pending:
            print('REVIEW',layer,plan.distance(a,b),a.net,b.net,a.track,b.track,a.r,b.l,use.get(a.net),use.get(b.net))
        for y,line in sorted(lines.items()):
            for z in line:
                if z.lo==z.l and z.hi==z.r:continue
                assert permitted(z)
                for side,lo,hi,old in [('left',z.l,z.lo,z.lo),('right',z.hi,z.r,z.hi)]:
                    if hi==lo:continue
                    l,r=(lo,min(hi+44,z.hi)) if side=='left' else (max(lo-44,z.lo),hi)
                    box=rect(y,l,r)
                    assert clear(box)
                    changes.append(dict(layer=layer,net=z.net,side=side,old_end=old,track=y,
                                        extension=hi-lo,box=box,old=[z.lo,z.hi]))
        del lines
    assert len(changes)>=len(edits)
    print('UPPER',len(changes),len(set(m['net'] for m in changes)),sum(m['extension'] for m in changes),collections.Counter(m['layer'] for m in changes))
    with out.open('x') as f:json.dump(changes,f,indent=1)
if __name__=='__main__':refine(*map(Path,sys.argv[1:]))
