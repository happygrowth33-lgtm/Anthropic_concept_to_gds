"""Memory of the states of linear attention per request, once and twice (a second copy lets a step be repeated), and what it means for the number of requests.   python state_mem.py"""
import json, sys
from pathlib import Path
W = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(W)); sys.path.insert(0, "$S/work_soc_models")
import modelfile as mf
M = Path("$S/work_soc_models/models")
T = {r["file"]: r for r in json.loads((W / "table3.json").read_text())}
for f in sorted(M.glob("*.toml")) + sorted((M / "future").glob("*.toml")):
    m = mf.load(f); t = mf.totals(m)
    if not t["state"]: continue
    r = T[m["file"]]
    out = []
    for c in ("8000", "114400", "294000"):
        if c not in r: continue
        per = t["kv"] * int(c) + t["once"] + t["state"]
        if m.get("kv"): per = m["kv"]["fixed"] + m["kv"]["per_token"] * int(c)
        room = r[c]["max_requests"] * per
        out.append(f"{c}: {per / 1e9:6.2f} GB per request, most requests {r[c]['max_requests']:5d} -> {int(room // (per + t['state'])):5d}, used {r[c]['requests']}")
    print(f"{m['model']['name'][:28]:28s} state {t['state'] / 1e9:5.2f} GB per request | " + " | ".join(out))
