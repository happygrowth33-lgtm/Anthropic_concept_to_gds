#!/bin/bash
# paths.sh <run> <stage.odb> [slack limit ps]   summary of late paths while the run's container lives; log in <run>/paths_<stage>.log
S=$(cd "$(dirname "$0")/../.." && pwd); cp lay/write/paths.tcl lay/runs/$1/; n=${2%.odb}
docker exec -e STAGE=$2 -e LIM=${3:-0} lay_$1 bash -c "cd /OpenROAD-flow-scripts/flow && source ../env.sh >/dev/null 2>&1; make DESIGN_CONFIG=/proj/flow/config.mk WORK_HOME=/work RUN_SCRIPT=/work/paths.tcl RUN_LOG_NAME_STEM=paths_$n run > /work/paths_$n.log 2>&1"
grep -E "RESULT|rror" lay/runs/$1/paths_$n.log | sed 's/RESULT//' | cut -c1-200
