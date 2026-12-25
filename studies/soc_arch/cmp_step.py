"""New chain model against final.json: base, all models."""
import json, sys, time
sys.dont_write_bytecode = True
from pathlib import Path
H = Path(__file__).resolve().parent
sys.path[:0] = [str(H / "dev/model")]
from step import modelfile as mf
from step.chain import Step
from step.package import Package
D = json.loads((H / "final.json").read_text())["base"]
only = sys.argv[1:] or mf.names()
bad = n = 0
t0 = time.process_time()
for f in only:
    m = mf.load(f)
    for c in (8000, 32000, 114400, 294000):
        old = D.get(f"{f}@{c}")
        if not old: continue
        r = Step(m, c, old["requests"]).run()
        n += 1
        d = r["tok_s"] / old["tok_s"] - 1
        if abs(d) > 2e-4 or abs(r["use"] - old["use"]) > 2e-4:
            bad += 1
            print(f"{f:24s} {c:6d} old {old['tok_s']} {old['use']} k {old.get('k')} new {r['tok_s']:.0f} {r['use']:.4f} share {r['share']}  {100*d:+.2f} %")
print("points", n, "different", bad, "seconds", round(time.process_time() - t0, 1))
