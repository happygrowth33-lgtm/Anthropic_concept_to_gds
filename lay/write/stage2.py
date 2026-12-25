#!/usr/bin/env python3
"""stage2.py <run> ...   what every finished step of a run says: set-up, hold, skew, slews, area (typical corner)"""
import glob, json, re, sys
from pathlib import Path
S = Path(__file__).resolve().parents[2] / "lay/runs"
for run in sys.argv[1:]:
    b = re.sub(r"_asap7_.*", "", run); print(run, (S / run / "state").read_text().strip() if (S / run / "state").exists() else "queued")
    for f in sorted(glob.glob(str(S / run / f"logs/asap7/{b}/base/*.json"))):
        j = json.load(open(f)); g = lambda k: next((v for x, v in j.items() if x.endswith(k)), None)
        v = dict(setup=g("timing__setup__ws"), tns=g("timing__setup__tns"), hold=g("timing__hold__ws"), skew=g("clock__skew__setup"), slews=g("timing__drv__max_slew"), slew_lim=g("timing__drv__max_slew_limit"),
                 caps=g("timing__drv__max_cap"), cells=g("design__instance__count__stdcell"), um2=g("design__instance__area__stdcell"), util=g("design__instance__utilization"),
                 wire=g("wirelength__estimated") or g("route__wirelength"), drc=g("route__drc_errors"), antenna=g("antenna__violating__nets"))
        v = {k: round(x, 2) if isinstance(x, float) else x for k, x in v.items() if x is not None}
        if len(v) > 1: print("  ", Path(f).stem, v)
