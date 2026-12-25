#!/bin/bash
# port_edges.sh <run> [stage, default 4_1_cts] : edges at the output pins with 30 fF behind them (flow/port_buffers.tcl of `read`), wires estimated, TT
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); b=${1%%_asap7_*}; st=${2:-4_1_cts}; R=lay/runs/$1/results/asap7/$b/base
RAMS=$(python3 -c "import json; print(json.load(open('lay/jobs/$1.json'))['kv'].get('RAMS',''))"); v=(); [ -n "$RAMS" ] && v=(-v $RAMS:/rams:ro)
cat > $S/build/lay_host/port_edges.tcl <<'T'
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
foreach f [glob -nocomplain /rams/*_TT.lib] { read_liberty $f }
read_db $::env(ODB); read_sdc $::env(SDC); set_propagated_clock [get_clocks clk]
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl; set_load 30 [all_outputs]; estimate_parasitics -placement
source /flow/port_buffers.tcl; puts "EDGES [port_edges]"
T
docker run --rm --name lay_host_edge --cpus 1 --cpu-shares 16384 -m 1500m -v $R:/r:ro -v $S/build/lay_host:/h:ro -v lay/flow:/flow:ro "${v[@]}" -e ODB=/r/$st.odb -e SDC=/r/$st.sdc openroad/orfs:latest \
  /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /h/port_edges.tcl 2>&1 | grep -v "WARNING\|agent-proxy" | tail -${LINES_OUT:-8} | cut -c1-300
