#!/bin/bash
# synth.sh <clock ps>  (PARAMS, SRC as environment): synthesis and timing of ucie_adapter
. "$(dirname "$(readlink -f "$0")")"/env.sh
cd ${SRC:-$S/ucie_repo}
export FLOW_ROOT=${FLOW_ROOT:-$S/synth_ucie_a} CPUS=1
R=rtl/ucie/ucie_adapter
export FILES="${R}_pkg.sv ${R}_tx.sv ${R}_rx.sv ${R}_sb.sv ${R}_lsm.sv ${R}.sv"
time timeout 5000 nice -n 10 flow/run_orfs.sh ucie_adapter asap7 $1 60 synth; echo "synth exit $?"
FLOW_ROOT=$FLOW_ROOT nice -n 10 flow/synth_sta.sh ucie_adapter asap7 $1
