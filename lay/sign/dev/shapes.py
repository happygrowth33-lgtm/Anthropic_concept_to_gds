import klayout.db as db, collections, sys
ly=db.Layout(); ly.read(sys.argv[1]); print("dbu", ly.dbu, "top", ly.top_cell().name, ly.top_cell().dbbox())
c=collections.Counter(); nonrect=collections.Counter(); weird=collections.Counter()
for cell in ly.each_cell():
    for li in ly.layer_indexes():
        i=ly.get_info(li)
        for s in cell.shapes(li).each():
            t = "box" if s.is_box() else "poly" if s.is_polygon() else "path" if s.is_path() else "text" if s.is_text() else "?"
            c[(i.layer,i.datatype,t,"top" if cell==ly.top_cell() else "sub")]+=1
            if t in("poly","path") and not s.polygon.is_box():
                nonrect[(i.layer,i.datatype,t)]+=1
                if not s.polygon.is_rectilinear(): weird[(i.layer,cell.name)]+=1
            if t=="path": weird[("path",i.layer,s.path_bgnext,s.path_endext,s.round_path,s.path.num_points())]+=1
for k,v in sorted(c.items()): print(k,v)
print("not boxes", dict(nonrect)); print("weird", dict(weird))
it=collections.Counter()
for i in ly.top_cell().each_inst(): it[(i.is_complex(), i.trans.angle, i.trans.is_mirror(), i.is_regular_array())]+=1
print(it)
