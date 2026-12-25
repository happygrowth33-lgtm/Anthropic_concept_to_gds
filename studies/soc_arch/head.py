"""What the last matrix and the choice of the next token cost: logits written to memory, read by the vector tiles, looked at once. And the size of the embeddings per die.   python head.py"""
import json, sys
from pathlib import Path
W = Path(__file__).resolve().parent
sys.path.insert(0, "$S/work_soc_models"); sys.dont_write_bytecode = True
import modelfile as mf
M = Path("$S/work_soc_models/models")
T = {r["file"]: r for r in json.loads((W / "table3.json").read_text())}
CL, NUM = 48, 16                    # clusters in the package; BF16 numbers a cluster compares per cycle: 8 FPUs x 2 (half of what 64-bit FPUs could do)
PORT = 64 * 128e9                   # bytes/s: 64 ports in the package, half of a port for this (written and read again)
rows = []
for f in sorted(M.glob("*.toml")) + sorted((M / "future").glob("*.toml")):
    m = mf.load(f); r = T[m["file"]]; q = 1 + m["draft"]["tokens"]; V, D = m["model"]["vocab"], m["model"]["hidden"]
    x = r.get("8000") or next(v for k, v in r.items() if k.isdigit())
    import math
    acc = None
    n = x["requests"]
    import importlib
    tok = n * q
    step = None
    rows.append((m["model"]["name"], q, V, D, tok * V / (CL * NUM) / 1e9 * 1e3, 2 * tok * V * 2 / PORT * 1e3, V * D * 2 / 1e9, x["tok_s_user"]))
sys.path.insert(0, str(W))
import perf3
for a in rows:
    name, q, V, D, look, mem, emb, user = a
    m = next(m for m in (mf.load(f) for f in sorted(M.glob("*.toml")) + sorted((M / "future").glob("*.toml"))) if m["model"]["name"] == name)
    acc, _ = perf3.accepted(m, q)
    step = acc / user * 1e3
    print(f"{name[:30]:30s} q {q:2d} vocab {V:7d}  step {step:6.1f} ms  look at logits {look:5.2f} ms = {100 * look / step:4.1f} %   memory {mem:5.2f} ms = {100 * mem / step:4.1f} %   embeddings per die, BF16 {emb:4.2f} GB")
