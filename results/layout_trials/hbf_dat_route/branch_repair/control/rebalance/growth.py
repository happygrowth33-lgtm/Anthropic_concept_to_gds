"""Explore stronger same-function output cells in free sites within each current row."""
from pathlib import Path
import re,sys,json,collections
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'drive'))
from drive_plan import space,boxes,overlap
if not __debug__:raise RuntimeError()
def lib(path):
    models={}
    def nm(a):return round(float(a)*1000)
    for m in re.finditer(r'^MACRO ((?:BUF|OR[234]|AO32|AO221|AND3)x\w+)_ASAP7_75t_R\n(.+?)^END \1_ASAP7_75t_R$',path.read_text(),re.M|re.S):
        key,text=m.groups()
        width=nm(re.search(r'SIZE ([.\d]+) BY 0.27 ;',text)[1])
        ports={}
        for p in re.finditer(r'^  PIN (\w+)\n(.*?)^  END \1$',text,re.M|re.S):
            name,info=p.groups()
            if 'USE SIGNAL' not in info:continue
            assert 'LAYER M1' in info and 'LAYER M2' not in info
            rects=[tuple(map(nm,s.split())) for s in re.findall(r'RECT (.*?) ;',info)]
            assert rects and min(map(len,rects))==max(map(len,rects))==4
            ports[name]=rects
        models[key]=(width,ports)
    return models

def margin(box,x,y):
    a,b,c,d=box
    return min(x-a,c-x,y-b,d-y)
def options(root,where):
    cells,terminals=space(where)
    models=lib(root/'OpenROAD-flow-scripts/flow/platforms/asap7/lef/asap7sc7p5t_28_R_1x_220121a.lef')
    report={}
    for name,g in cells.items():
        src=g['kind']
        if src not in models:continue
        x,y=g['x'],g['y']
        assert g['x2']-x==models[src][0] and set(g['pins'])==set(models[src][1])
        def parts(k):
            typ,d=k.split('x')
            return typ,int(d.rstrip('f'))
        typ,drive=parts(src)
        feasible={}
        for key,model in models.items():
            typ2,d=parts(key)
            if typ2!=typ or d<=drive or (typ=='BUF' and d>12):continue
            w,pins=model
            assert set(pins)==set(g['pins']) and w%54==0
            places=[]
            for tx in range(x-54*g['left'],g['x2']+54*g['right']-w+1,54):
                good={}
                for pin,(net,u,v,loads) in g['pins'].items():
                    targets=sorted((margin(bb,u,v),bb) for bb in terminals[net])
                    if not targets or targets[-1][0]<0 or (len(targets)>1 and targets[-2][0]>=0):break
                    gap,area=targets[-1]
                    rects=list(boxes(g,model,tx,pin))
                    inside=max(overlap(b,area) for b in rects)
                    # OpenDB getAvgXY returns the mean of the rectangle centres.
                    cx,cy=[sum((b[i]+b[i+2])//2 for b in rects)//len(rects) for i in (0,1)]
                    safety=margin(area,cx,cy)
                    if safety<6 or inside<16:break
                    good[pin]=dict(net=net,m1_area=area,old_center=[u,v],estimate=[cx,cy],edge_nm=safety,overlap_nm=inside)
                else:
                    distance=sum(abs(p['old_center'][0]-p['estimate'][0])+abs(p['old_center'][1]-p['estimate'][1]) for p in good.values())
                    places.append((max(0,25-min(p['edge_nm'] for p in good.values())),distance,abs(x-tx),tx,good))
            if places:
                p=min(places)
                feasible[key]=dict(left=p[3],cost_nm=p[1],width=w,pins=p[4])
        report[name]=dict(old=src,base=g,feasible=feasible)
        print(name,src,' '.join('%s@%+d'%(k,v['left']-x) for k,v in feasible.items()))
    (where/'options.json').write_text(json.dumps(report,indent=1)+'\n')
if __name__=='__main__':options(*map(Path,sys.argv[1:]))
