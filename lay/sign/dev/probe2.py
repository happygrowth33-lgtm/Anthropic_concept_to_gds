import klayout.db as db
R=db.Region; B=db.Box; E=db.Edge; ES=db.Edges
def opts(metrics, rect=0): return [False, metrics, None, None, None, True, R.NoOppositeFilter, R.RectFilter(rect), False, R.IgnoreProperties, R.IncludeZeroDistanceWhenTouching]
def eopts(metrics): return [False, metrics, None, None, None, R.IncludeZeroDistanceWhenTouching]
def reg(*b): 
    r=R()
    for x in b: r.insert(B(*x))
    return r
Eu, Pr = R.Euclidian, R.Projection
def show(t, x): print(t, "->", " | ".join(sorted(str(i).replace(" props={}","") for i in x.each())) or "nothing")
# rect filter: how much of a side must be in error
for o,i,n in (((0,0,100,20),(0,0,100,10),"bottom all, left/right half"), ((0,0,100,20),(0,3,100,20),"top"), ((0,0,10,10),(0,0,10,10),"all four same"),((0,0,10,30),(0,5,10,15),"metal wider in y: left+right partial"),((0,0,10,30),(0,0,10,15),"left,right partial, bottom full"),((0,5,10,15),(0,0,10,30),"via larger")):
    for f in ("NoRectFilter","OneSideAllowed","TwoConnectedSidesAllowed","TwoOppositeSidesAllowed","FourSidesAllowed"):
        show(f"{n:40} {f:26}", reg(o).enclosing_check(reg(i),1,*opts(Pr,getattr(R,f).to_i())))
# edges
def ed(*l):
    e=ES()
    for x in l: e.insert(E(*x))
    return e
show("edges merged same dir touching", ed((0,0,10,0),(10,0,20,0)).merged())
show("edges merged opposite dir touching", ed((0,0,10,0),(20,0,10,0)).merged())
show("edges merged opposite overlap", ed((0,0,10,0),(15,0,5,0)).merged())
show("edges merged same overlap", ed((0,0,10,0),(5,0,15,0)).merged())
show("edges with_length on touching opposite", ed((0,0,10,0),(20,0,10,0)).with_length(15,None,False))
box=reg((0,0,20,20))
show("edge & region, on border same dir", ed((0,20,30,20)) & box)
show("edge & region, on border other dir", ed((30,20,-5,20)) & box)
show("edge & region, inside", ed((-5,10,30,10)) & box)
show("edge & region, touching end", ed((20,10,30,10)) & box)
show("edge - region, on border", ed((0,20,30,20)) - box)
show("edge - region, on border other dir", ed((30,20,-5,20)) - box)
show("edge - region, inside", ed((-5,10,30,10)) - box)
show("edge - region, touching end", ed((20,10,30,10)) - box)
show("edges - edges same", ed((0,0,10,0)) - ed((5,0,20,0)))
show("edges - edges opposite", ed((0,0,10,0)) - ed((20,0,5,0)))
show("edges & edges opposite", ed((0,0,10,0)) & ed((20,0,5,0)))
show("edges & edges touching", ed((0,0,10,0)) & ed((10,0,20,0)))
show("edges not_interacting region touching", ed((20,10,30,10),(20,20,30,20),(21,0,30,0)).not_interacting(box))
show("region not_interacting edges touching", reg((0,0,20,20),(30,0,40,20),(60,60,70,70)).not_interacting(ed((20,10,25,10),(28,20,30,20))))
show("extended_out", ed((0,0,10,0),(0,0,0,10)).extended_out(3))
show("corners 0 90", reg((0,0,20,20),(20,5,30,10)).corners(0.0,90.0,1,True,True,False,False))
show("corners kissing", reg((0,0,20,20),(20,20,30,30)).corners(0.0,90.0,1,True,True,False,False))
show("edges space eucl", ed((0,0,10,0),(13,5,30,5)).space_check(7,*eopts(Eu)))
show("edges space eucl other dir", ed((0,0,10,0),(30,5,13,5)).space_check(7,*eopts(Eu)))
show("edges separation", ed((0,0,10,0)).separation_check(ed((30,5,13,5)),7,*eopts(Eu)))
show("edges separation swapped", ed((30,5,13,5)).separation_check(ed((0,0,10,0)),7,*eopts(Eu)))
show("with_angle 90 region width", reg((0,0,5,5)).width_check(6,False,Pr,None,None,None,True,False,R.IgnoreProperties,R.IncludeZeroDistanceWhenTouching).with_angle(90,False))
show("sized 0 -5", reg((0,0,20,20),(20,5,30,10)).sized(0,-5,2))
show("sized -5 0", reg((0,0,20,20),(20,5,30,10)).sized(-5,0,2))
show("sized -10 -10 of 20 box", reg((0,0,20,20)).sized(-10,-10,2))
show("sized -15 of 20 box", reg((0,0,20,20)).sized(-15,-15,2))
show("polygons of zero distance pair", reg((0,0,20,20)).enclosing_check(reg((0,3,10,17)),4,*opts(Pr)).polygons())
show("polygons of corner pair", (reg((0,0,10,10))+reg((12,15,30,30))).space_check(6,*opts(Eu)).polygons())
show("polygons of corner pair merged", (reg((0,0,10,10))+reg((12,15,30,30))).space_check(6,*opts(Eu)).polygons().merged())
show("area 0..", reg((0,0,10,10)).with_area(0,100,False)); show("area 0..101", reg((0,0,10,10)).with_area(0,101,False)); show("area ==0 not", reg((0,0,10,10)).with_area(0,True))
show("bbox height without", reg((0,0,10,10)).with_bbox_height(10,True))
show("bbox height range (0,10) without", reg((0,0,10,10)).with_bbox_height(0,10,True))
show("length (0,10)", reg((0,0,10,30)).edges().with_length(0,10,False)); show("length (10,None)", reg((0,0,10,30)).edges().with_length(10,None,False))
