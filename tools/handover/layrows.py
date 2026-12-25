"""Rows of the finished layouts, merged by block/node/clock/variant with the rows of the repository.
  python layrows.py <repo with results/layout.json> [<more places to write the merged file to> ...]"""
import json, os, shutil, subprocess, sys
from pathlib import Path
S = Path("$S")
tmp = S / "dbg/layrows"
shutil.rmtree(tmp, ignore_errors=True)
(tmp / "flow").mkdir(parents=True); (tmp / "results").mkdir()
shutil.copy(Path(sys.argv[1]) / "flow/collect.py", tmp / "flow/collect.py")
for d in ("ontology", "rtl", "tb", "model", "docs", "third_party", "rules"): (tmp / d).symlink_to((Path(sys.argv[1]) / d).resolve())
subprocess.run([sys.executable, "flow/collect.py"], cwd=tmp, check=True, capture_output=True,
               env={**os.environ, "FLOW_ROOT": f"{S}/collect_runs:{S}/pnr18:{S}/dbg/layrows_runs"})
new = json.loads((tmp / "results/layout.json").read_text())
old = json.loads((Path(sys.argv[1]) / "results/layout.json").read_text())
key = lambda d: (d["block"], d["node"], d["clock_ps"], d.get("variant", ""))
rows = {key(d): d for d in old}
for d in new:
    print("new" if key(d) not in rows else "same" if rows[key(d)] == d else "CHANGED", key(d), {k: v for k, v in d.items() if k in ("cells", "core_um2", "route_drc", "fmax_mhz_TT", "power_busy_mw", "power_idle_mw")})
    rows[key(d)] = d
out = json.dumps([rows[k] for k in sorted(rows)], indent=1)
for p in sys.argv[1:]:
    (Path(p) / "results").mkdir(parents=True, exist_ok=True)
    (Path(p) / "results/layout.json").write_text(out)
print(len(rows), "rows")
