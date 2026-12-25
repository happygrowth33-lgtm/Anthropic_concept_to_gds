"""Every number of the report, straight from the result files.
It finds its files beside itself (work/hbf_blk) and in the repository above."""
import os, json, re
from pathlib import Path
W = Path(__file__).resolve().parent; S = M = W.parents[1]        # the folder of this script, the repository
S = S; R = M / "results"
def load(f): return json.loads((R / f).read_text())
t = load("hbf_blk_tests.json"); print("== tests")
kinds = {}
for k, r in t.items():
    kind = re.search(r"\b(blk|cmd|reset|size|wear)\b", k)[1]; n = kinds.setdefault(kind, [0, 0, 0]); n[0] += r["passed"]; n[1] += len(r["failed"]); n[2] += r["simulated_cycles"]
    print(f"  {k}: {r['passed']} passed, failed {r['failed']}, {r['simulated_cycles']:,} cycles, {r.get('date')}, {r['sources']}")
print("  sum per kind:", {k: f"{a} passed, {b} failed, {c:,} cycles" for k, (a, b, c) in kinds.items()})
mix = sum(r["passed"] for k, r in t.items() if "any_mix" in k and "old_block" not in k)
for f in ("hbf_blk_times.json", "hbf_blk_wear.json", "hbf_blk_cover.json", "hbf_blk_synth.json", "hbf_blk_bugs.json"):
    p = R / f
    if p.exists(): print("==", f, "\n  ", p.read_text()[:2600].replace("\n", " "))
