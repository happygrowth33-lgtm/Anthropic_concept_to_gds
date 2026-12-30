"""Fixed-cell sensitivity only. All nonzero shifts require fresh floorplanning."""
import sys,json,itertools
from pathlib import Path
def run(base):
    mm={}; nets=[]; endpoints=0
    for s in (base/'nets.txt').read_text().splitlines():
        if s.startswith('LANE '):
            _,nm,t,x,y,u,v,orient=s.split()
            assert orient=='R0' and t=='swiglu_lane'
            mm[nm]=tuple(map(int,(x,y,u,v)))
        if s.startswith('NET '):
            n,rect,raw=s[4:].split('|')
            boxes=list(map(int,rect.split()))
            pins=[]
            it=iter(raw.split())
            for m,term,x,y in zip(it,it,it,it):
                pins.append((m,term,int(x),int(y)))
                endpoints+=1
            assert pins
            nets.append((n,boxes,pins))
    assert len(nets)==2372 and len(mm)==4
    placed=[tuple(map(int,s.split())) for s in (base/'cells.tsv').read_text().splitlines()]
    def hpwl(rect,pins,delta):
        xs=rect[::2]+[p[2] for p in pins]
        ys=rect[1::2]+[p[3]-delta for p in pins]
        return max(xs)-min(xs)+max(ys)-min(ys)
    before=[hpwl(box,p,0) for n,box,p in nets]
    curve=[]
    for delta in [0,1728,3456,5184,6912,8640,10368,12096,13824,15552,17280,19008,20736]:
        after=[hpwl(box,p,delta) for n,box,p in nets]
        hit=locked=0
        for x,y,u,v,fixed in placed:
            if any((min(u,b)>max(x,a)) and (min(v,t-delta)>max(y,h-delta)) for a,h,b,t in mm.values()):
                hit+=1
                locked+=fixed
        isdata=[i for i,(_,_,pins) in enumerate(nets) if any(p[1].startswith('y[') for p in pins)]
        assert len(isdata)==1856
        m=dict(shift_down_nm=delta,top_clearance_nm=6912+delta,signal_hpwl_nm=sum(after),
               change_percent=round(100*(sum(after)/sum(before)-1),4),longest_nm=max(after),
               input_data_hpwl_nm=sum(after[i] for i in isdata),
               shorter=sum(b<a for a,b in zip(before,after)),longer=sum(b>a for a,b in zip(before,after)),
               cells_to_move=hit,fixed_cells_to_regenerate=locked)
        curve.append(m)
        print(delta,m['change_percent'],hit,locked,m['longest_nm'])
    assert curve[0]['cells_to_move']==0
    return dict(scope='Translation of four lanes at constant die size. HPWL of the 2372 attached signal nets with the other terminals stationary. Includes overlaps only as relocation counts. Not a placeable layout or route estimate.',
                endpoints=endpoints,instances=mm,variants=curve)
if __name__=='__main__':
    Path(sys.argv[2]).write_text(json.dumps(run(Path(sys.argv[1])),indent=2)+'\n')
