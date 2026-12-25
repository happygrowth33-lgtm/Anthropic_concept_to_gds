import klayout.db as db, random
ly = db.Layout(); ly.dbu = 0.00025; rnd = random.Random(5); top = ly.create_cell("top"); l = {n: ly.layer(n, 0) for n in (50, 60, 85)}
a = ly.create_cell("a"); [a.shapes(l[n]).insert(db.Box(rnd.randint(-900, 0), rnd.randint(-900, 0), rnd.randint(1, 900), rnd.randint(1, 1400))) for n in l]
b = ly.create_cell("b")
for k in range(12): b.insert(db.CellInstArray(a.cell_index(), db.Trans(rnd.randint(0, 7), rnd.randint(-40000, 40000), rnd.randint(-40000, 40000)), db.Vector(rnd.choice((-1, 1)) * rnd.randint(500, 3000), 0), db.Vector(0, rnd.choice((-1, 1)) * rnd.randint(500, 3000)), rnd.randint(1, 30), rnd.randint(1, 30)))
for k in range(30): top.insert(db.CellInstArray(b.cell_index(), db.Trans(rnd.randint(0, 7), rnd.randint(-400000, 400000), rnd.randint(-400000, 400000)), db.Vector(rnd.randint(50000, 90000), 0), db.Vector(0, -rnd.randint(50000, 90000)), rnd.randint(1, 4), rnd.randint(1, 4)))
for k in range(6): top.insert(db.CellInstArray(a.cell_index(), db.Trans(rnd.randint(0, 7), rnd.randint(-400000, 400000), rnd.randint(-400000, 400000)), db.Vector(0, 1300), db.Vector(-1700, 0), 200, 150))
for k in range(3000): top.shapes(l[50]).insert(db.Box(*(lambda x, y: (x, y, x + rnd.randint(1, 5000), y + rnd.randint(1, 90000)))(rnd.randint(-400000, 400000), rnd.randint(-400000, 400000))))
ly.write("lay/sign/dev/arrays.gds"); print("written")
