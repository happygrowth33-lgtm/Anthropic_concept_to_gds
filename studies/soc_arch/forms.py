"""Which attention, index and expert forms the described models need: heads, sizes, candidates. Read only."""
import sys
from pathlib import Path
M = Path("$S/work_soc_models")
sys.path.insert(0, str(M)); sys.dont_write_bytecode = True
import modelfile as mf
for f in sorted((M / "models").glob("*.toml")) + sorted((M / "models/future").glob("*.toml")):
    m = mf.load(f); ops = mf.expand(m); q = 1 + m["draft"]["tokens"]
    seen = {}
    for k in mf.runs(m):
        seen[k] = seen.get(k, 0) + 1
    print(m["model"]["name"], "q", q, "hidden", m["model"]["hidden"], "vocab", m["model"]["vocab"], "moe", {a: b for a, b in m.get("moe", {}).items() if a in ("experts", "choices", "input", "width", "weight", "weight_run", "act", "function", "router", "gated", "expert_norm", "zero")})
    for k, n in seen.items():
        o = ops[k]
        for t in o["scan"]:
            print(f"   {n:3d} x {k:10s} scan heads {t['heads']} dim {t['dim']} fmt {t['fmt']} unit {t['unit']} every {t['every']} limit {t['limit']} bytes {t['bytes']}", {a: b for a, b in m['layer'][k].get('index', {}).items()})
        for t in o["attend"]:
            print(f"   {n:3d} x {k:10s} attend heads {t['heads']} key {t['key']} value {t['value']} kv {t['kv']} cand {t['cand']} bytes {t['bytes']} shared {t['shared']}")
        for t in o["state"]:
            print(f"   {n:3d} x {k:10s} state heads {t['heads']} key {t['key']} value {t['value']} bytes {t['bytes']}")
