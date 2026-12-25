#!/bin/bash
# cts_try.sh <run> <name> "<arguments of clock_tree_synthesis>" ["x y" of the clock pin]   clock tree on the finished placement of a run whose
# container still works; log in <run>/cts_<name>.log
S=$(cd "$(dirname "$0")/../.." && pwd); run=$1; cp lay/write/cts_try.tcl lay/runs/$run/
docker exec -e ARGS="$3" -e CLKPIN="${4:-}" lay_$run bash -c "cd /OpenROAD-flow-scripts/flow && source ../env.sh >/dev/null 2>&1; make DESIGN_CONFIG=/proj/flow/config.mk WORK_HOME=/work RUN_SCRIPT=/work/cts_try.tcl RUN_LOG_NAME_STEM=cts_$2 run > /work/cts_$2.log 2>&1"
grep -E "RESULT|setup skew|latency" lay/runs/$run/cts_$2.log | cut -c1-170; tail -2 lay/runs/$run/cts_$2.log | cut -c1-200
