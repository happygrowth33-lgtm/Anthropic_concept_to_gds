import klayout.db as k, collections, sys
l = k.Layout(); l.read(sys.argv[1]); c = collections.Counter()
for cell in l.each_cell():
    for i in l.layer_indexes():
        for s in cell.shapes(i).each():
            if s.is_box() or s.is_text(): continue
            p = s.polygon
            if p and not p.is_rectilinear(): f = l.get_info(i); c[(cell.name, f.layer, f.datatype, p.num_points(), str(p.bbox()))] += 1
for x, n in c.items(): print(x, n)
print(sorted({(l.get_info(i).layer, l.get_info(i).datatype) for i in l.layer_indexes()}))
