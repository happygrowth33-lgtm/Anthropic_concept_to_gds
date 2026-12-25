#!/bin/bash
# timing at the RDI with 350 ps left on our side (650 ps for band, wires and the neighbour), on the netlist of the synthesis; log named after the RTL
. "$(dirname "$(readlink -f "$0")")"/env.sh
W=$(dirname "$(readlink -f "$0")"); sum=$(python3 -B $S/ucie_repo/tb/ucie/adapter/run.py version | grep -o "'rtl': '[0-9a-f]*'" | cut -d\' -f4)
docker run --rm --name ucie_a_rdi_$$ --cpu-shares 4096 -e IN=650 -e OUT=650 -v $S/synth_ucie_a/ucie_adapter_asap7_1000:/work:ro -v $W:/t:ro openroad/orfs:latest \
  bash -c "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_splash /t/rdi_sta.tcl" > $W/sta_$sum.log 2>&1
echo $W/sta_$sum.log; grep -A6 "^-- r_" $W/sta_$sum.log | grep "^-- \|slack\|^[a-z_].*  *-\?[0-9.]*$" | head -80
