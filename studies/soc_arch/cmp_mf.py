"""New reader against the old one, all models."""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
H = Path(__file__).resolve().parent
sys.path[:0] = [str(H), str(H.parent / "work_soc_models"), str(H / "dev/model")]
import modelfile as old, perf3 as perf
from step import modelfile as new
bad = 0
for n in new.names():
    a, b = old.load(new.FOLDER / f"{n}.toml") if (new.FOLDER / f"{n}.toml").exists() else old.load(new.FOLDER / f"future/{n}.toml"), new.load(n)
    A, B = old.expand(a), new.expand(b)
    assert A.keys() == B.keys() and old.runs(a) == new.runs(b) and old.schedule(a["model"]["layers"]) == new.schedule(b["model"]["layers"])
    for k in A:
        x, y = A[k], B[k]
        for t, u in zip(x["matrix"], y["matrix"]):
            for f in ("n", "i", "o", "g", "w", "beside", "x"):
                if t[f] != u[f]: bad += 1; print(n, k, t, u)
        assert len(x["matrix"]) == len(y["matrix"])
        for t, u in zip(x["attend"], y["attend"]):
            for f in u:
                if t[f] != u[f]: bad += 1; print(n, k, t, u)
        for t, u in zip(x["scan"], y["scan"]):
            for f in u:
                if t[f] != u[f]: bad += 1; print(n, k, t, u)
        for t, u in zip(x["state"], y["state"]):
            for f in u:
                if t[f] != u[f]: bad += 1; print(n, k, t, u)
        for f in y["vec"]:
            if x["vec"][f] != y["vec"][f]: bad += 1; print(n, k, f, x["vec"], y["vec"])
        if (x["experts"], x["grow"], x["once"]) != (y["experts"], y["grow"], y["once"]): bad += 1; print(n, k, x["grow"], y["grow"], x["once"], y["once"])
        if x["experts"]:
            o = {**a["moe"], **a["layer"][k].get("moe", {})}
            f = o.get("weight_run", o["weight"])
            if perf.pages(a, f)[2] != new.expert_bytes(b, f): bad += 1; print(n, k, f, perf.pages(a, f), new.expert_bytes(b, f))
    q = 1 + a["draft"]["tokens"]
    if perf.accepted(a, q) != new.accepted(b): bad += 1; print(n, perf.accepted(a, q), new.accepted(b))
print("models", len(new.names()), "differences", bad)
