#!/bin/bash
# slews.sh <run> <stage>: nets above the slew or capacitance limit, sorted by what they drive (enables of clock gates, FDI, AXI, the rest)
S=${S:?the folder that holds lay/, build/ and eda/}; R=lay/runs/$1
docker run --rm --name link_slews_$$ --memory 1600m -v $R:/work:ro -v lay/link:/l:ro -v lay/link/rams:/rams:ro -e BLOCK=hbf_link_dev -e STAGE=$2 --cpu-shares 4096 \
  openroad/orfs:latest bash -lc "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /l/slews.tcl" | grep "^NET\|^PORT\|Error\|ERROR" > lay/link/tmp/slews_$2.txt
$S/eda/bin/python - lay/link/tmp/slews_$2.txt <<'PY'
import sys, collections
nets, pins, worst = collections.Counter(), collections.Counter(), collections.defaultdict(float)
for l in open(sys.argv[1]):
    if not l.startswith("NET"): continue
    w, lim, n, loads, gates, driver, net = l[4:].split()
    k = ("enables of clock gates" if int(gates) * 2 >= int(loads) else "FDI" if net.startswith(("pl_", "lp_")) else "AXI" if net.startswith(("m_", "ar_", "aw_", "w_", "r_", "b_")) else "other")
    nets[k] += 1; pins[k] += int(n); worst[k] = max(worst[k], float(w))
print(f"{'group':28}{'nets':>6}{'pins':>7}{'worst ps':>10}")
for k in sorted(pins, key=lambda k: -pins[k]): print(f"{k:28}{nets[k]:6}{pins[k]:7}{worst[k]:10.0f}")
print(f"{'sum':28}{sum(nets.values()):6}{sum(pins.values()):7}")
PY
