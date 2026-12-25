#!/usr/bin/env python3
"""Numbers of the stages of a run: stage.py <run> ...   set-up and hold slack, cells, area, utilisation, slew and capacitance violations."""
import json, re, sys
from pathlib import Path
RUNS = Path(__file__).resolve().parents[2] / "lay/runs"
for run in sys.argv[1:]:
    b = re.match(r"(.+?)_asap7_", run)[1]; d = RUNS / run / f"logs/asap7/{b}/base"
    print(run)
    for f in sorted(d.glob("*.json")):
        try: j = json.loads(f.read_text())
        except ValueError: continue
        v = {k.split("__", 1)[1]: x for k, x in j.items()}
        if "timing__setup__ws" not in v and "route__drc_errors" not in v: continue
        g = lambda k: v.get(k, "-")
        r = lambda k: round(v[k], 3) if isinstance(v.get(k), (int, float)) else "-"
        print(f"  {f.stem:18} setup {r('timing__setup__ws')} hold {r('timing__hold__ws')} skew {r('clock__skew__setup')} cells {g('design__instance__count__stdcell')} "
              f"um2 {r('design__instance__area__stdcell')} util {r('design__instance__utilization__stdcell')} slew {g('timing__drv__max_slew')} cap {g('timing__drv__max_cap')} "
              f"drc {g('route__drc_errors')} wire {r('route__wirelength')} ant {g('antenna__violating__nets')}")
