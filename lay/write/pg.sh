#!/bin/bash
# pg.sh <run> <stage, e.g. 5_1_grt.odb>   power grid check while the run's container lives
S=$(cd "$(dirname "$0")/../.." && pwd); cp lay/write/pg.tcl lay/runs/$1/
docker exec -e STAGE=$2 lay_$1 bash -c "cd /OpenROAD-flow-scripts/flow && source ../env.sh >/dev/null 2>&1; timeout 300 make DESIGN_CONFIG=/proj/flow/config.mk WORK_HOME=/work RUN_SCRIPT=/work/pg.tcl RUN_LOG_NAME_STEM=pg run 2>&1" | grep -E 'RESULT|PSM|rror' | cut -c1-200 | head -${3:-12}
