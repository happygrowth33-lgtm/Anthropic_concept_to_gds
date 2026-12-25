import klayout.db as db
R=db.Region; B=db.Box; E=db.Edge; ES=db.Edges
def opts(metrics, rect=0): return [False, metrics, None, None, None, True, R.NoOppositeFilter, R.RectFilter(rect), False, R.IgnoreProperties, R.IncludeZeroDistanceWhenTouching]
def wopts(metrics): return [False, metrics, None, None, None, True, False, R.IgnoreProperties, R.IncludeZeroDistanceWhenTouching]
def reg(*b): 
    r=R()
    for x in b: r.insert(B(*x))
    return r
Eu, Pr = R.Euclidian, R.Projection
def show(t, x): print(t, "->", " | ".join(sorted(str(i) for i in x.each())) or "nothing")
a=reg((0,0,10,10)); b=reg((12,15,30,30))
show("space eucl corner d=6 s=(2,5)", (a+b).space_check(6,*opts(Eu)))
show("space eucl corner d=5", (a+b).space_check(5,*opts(Eu)))
show("space proj corner d=6", (a+b).space_check(6,*opts(Pr)))
show("space proj, projections touch in a point", (a+reg((10,15,30,30))).space_check(6,*opts(Pr)))
show("space eucl, same", (a+reg((10,15,30,30))).space_check(6,*opts(Eu)))
show("space eucl d exactly 5 with s=5", (a+reg((5,15,30,30))).space_check(5,*opts(Eu)))
show("kissing corner space eucl", (a+reg((10,10,30,30))).space_check(6,*opts(Eu)))
show("kissing corner space proj", (a+reg((10,10,30,30))).space_check(6,*opts(Pr)))
show("kissing corner width eucl", (a+reg((10,10,30,30))).width_check(6,*wopts(Eu)))
show("kissing polygons merged", (a+reg((10,10,30,30))).merged())
show("space eucl partial overlap", (a+reg((5,13,30,30))).space_check(6,*opts(Eu)))
show("space proj partial overlap", (a+reg((5,13,30,30))).space_check(6,*opts(Pr)))
show("width eucl", reg((0,0,5,100)).width_check(6,*wopts(Eu)))
show("width of L neck eucl", reg((0,0,50,20),(46,18,100,60)).width_check(6,*wopts(Eu)))
show("width of L neck proj", reg((0,0,50,20),(46,18,100,60)).width_check(6,*wopts(Pr)))
show("separation touching", a.separation_check(reg((10,2,20,8)),6,*opts(Pr)))
show("separation touching corner", a.separation_check(reg((10,10,20,18)),6,*opts(Pr)))
show("separation touching corner eucl", a.separation_check(reg((10,10,20,18)),6,*opts(Eu)))
show("separation overlapping", a.separation_check(reg((8,2,20,8)),6,*opts(Pr)))
show("enclosing 0 1 2 3", reg((0,0,20,20)).enclosing_check(reg((0,1,18,17)),4,*opts(Pr)))
show("enclosing stick out", reg((0,0,20,20)).enclosing_check(reg((-2,5,10,10)),4,*opts(Pr)))
show("enclosing abutting outside", reg((0,0,20,20)).enclosing_check(reg((20,5,30,10)),4,*opts(Pr)))
for f in ("OneSideAllowed","TwoSidesAllowed","TwoConnectedSidesAllowed","TwoOppositeSidesAllowed","ThreeSidesAllowed","FourSidesAllowed"):
    fi=getattr(R,f).to_i()
    print(f, fi)
    for n,(o,i) in dict(one=((0,0,100,20),(50,0,60,10)), opp=((0,0,100,20),(50,0,60,20)), conn=((0,0,100,20),(0,0,10,10)), three=((0,0,100,20),(0,0,10,20)), four=((0,0,100,20),(0,0,100,20))).items():
        show("   "+n, reg(o).enclosing_check(reg(i),4,*opts(Pr,fi)))
    show("   opp, metal not a box", reg((0,0,100,20),(0,0,20,50)).enclosing_check(reg((50,0,60,20)),4,*opts(Pr,fi)))
