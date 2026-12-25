"""Second change for the ontology page: the search now also has designs with one expert tile per flash channel (field expert_tiles). python3 onto_tiles.py ONTOLOGY_FOLDER"""
import sys
from pathlib import Path
D = Path(sys.argv[1])

def edit(name, *pairs):
    p = D / name
    s = p.read_text()
    for a, b in pairs:
        assert s.count(a) == 1, (name, s.count(a), a[:90])
        print(f"{name}:{s[:s.index(a)].count(chr(10)) + 1}: {b[:150]}")
        s = s.replace(a, b)
    p.write_text(s)

edit("page.py",
     ('for r in explore if (r["hbf"], r["hbm"], r["f8"], r["ctx"]) == (4, 8, F8, 294)]', 'for r in explore if (r["hbf"], r["hbm"], r["expert_tiles"], r["f8"], r["ctx"]) == (4, 8, 2, F8, 294)]'),
     ('r["memory_watt"], r["pins"], int(bool(r.get("pareto")))]', 'r["memory_watt"], r["pins"], int(bool(r.get("pareto"))), r["expert_tiles"]]'),
     ('(r["model"], r["n"], r["nand"], r["ctx"], r["f8"], r["split"]) == (k, 128, "2us", 294, F8, 0)', '(r["model"], r["n"], r["nand"], r["ctx"], r["expert_tiles"], r["f8"], r["split"]) == (k, 128, "2us", 294, 2, F8, 0)'))
edit("page.html",
     ("p[0]===4&&p[1]===8&&p[2]===D.f8&&p[3]===128)", "p[0]===4&&p[1]===8&&p[2]===D.f8&&p[3]===128&&p[11]===2)"),
     ("${p[2]} PFLOPS of FP8, ${p[3]} requests.", "${p[2]} PFLOPS of FP8${p[11]===1?', one FP4 tile per flash channel instead of two':''}, ${p[3]} requests."),
     ("HBM4 stacks and ${best[2]} PFLOPS of FP8 it gets faster,", "HBM4 stacks and ${best[2]} PFLOPS of FP8${best[11]===1?' (one FP4 tile per flash channel, attention tiles in the place of the other; no circuit is built like that)':''} it gets faster,"))
