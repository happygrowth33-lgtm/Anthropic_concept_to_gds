import klayout.db as db
ly=db.Layout(); ly.read("lay/runs/hbf_rd_dir_asap7_900_PL_LG7_cg_hard/results/asap7/hbf_rd_dir/base/6_final.gds"); t=ly.top_cell()
for name,x,y,m in (("_07078_",55.872,26.739,30),("net3533",64.764,13.062,30),("net3485",46.757,35.184,40)):
    q=db.DBox(x-0.12,y-0.12,x+0.12,y+0.12).to_itype(ly.dbu); print("==",name)
    for l in (20,25,30,35,40,45,50):
        r=t.begin_shapes_rec_touching(ly.layer(l,0),q)
        while not r.at_end():
            s=r.shape(); b=(r.trans()*s.bbox()).to_dtype(ly.dbu); p=s.property(1)
            if p==name or (not p and l==m) or p is None and l in (25,35,45): print("  ",l,b,p, [ly.cell(e.specific_trans() and e.inst().cell_index).name if hasattr(e,"inst") else "" for e in r.path()][:1] if False else (ly.cell(r.cell_index()).name))
            r.next()
