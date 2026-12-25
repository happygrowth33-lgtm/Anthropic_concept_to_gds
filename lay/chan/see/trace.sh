#!/bin/bash
# trace.sh <run> <step, e.g. 4_1_cts> <instance> ...: where a way of the strip comes from and goes to (trace.tcl)
S=@ROOT@ r=lay/runs/$1; b=${1%%_asap7*}; db=results/asap7/$b/base/$2.odb; shift 2
docker run --rm --name chan_trace --memory 1500m --cpu-shares 16384 -v $r:/in:ro -v lay/chan/see/trace.tcl:/t.tcl:ro -e DB=$db -e "WHO=$*" openroad/orfs:latest \
  /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /t.tcl 2>&1 | grep -v "WARNING\|^$"
