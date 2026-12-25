#!/bin/bash
# cuts.sh <run> "<x> <x> ..." [stage, default 6_final] : see cuts.tcl
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); b=${1%%_asap7_*}; R=lay/runs/$1/results/asap7/$b/base; [ -d "$1" ] && R=$1
docker run --rm --name lay_host_cuts --cpus 1 --cpu-shares 16384 -m 2000m -v $R:/r:ro -v lay/host:/h:ro -e ODB=/r/${3:-6_final}.odb -e CUTS="$2" openroad/orfs:latest \
  /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /h/cuts.tcl 2>&1 | grep "^CUTS\|rror"
