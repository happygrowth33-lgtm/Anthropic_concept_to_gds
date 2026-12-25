#!/bin/bash
# sta.sh <run> <stage, e.g. 4_1_cts or 6_final> <tcl commands>: timing questions to a layout at TT, wires estimated (or extracted, if there is a .spef). Memories and macros as in the job.
S=$S; L=$S/lay; r=$1; b=${r%%_asap7*}; st=$2; q=$3; d=$L/runs/$r; [ -d $d/results ] || d=$L/npu/try/$r
eval $(python3 - "$L/jobs/$r.json" <<'P'
import json,sys,re
from pathlib import Path
kv=json.load(open(sys.argv[1])); ps=kv["ps"]; kv=kv["kv"]; mac=kv.get("MACROS","").split(); L=Path(sys.argv[1]).parents[1]
print("RAMS="+kv.get("RAMS","")); print("PS=%s"%ps); print('MAC="'+" ".join(re.sub(r"_asap7.*","",Path(m).name) for m in mac)+'"')
print('VOL="'+" ".join(f"-v {L/'runs'/m}:/macros/{re.sub(r'_asap7.*','',Path(m).name)}:ro" for m in mac)+'"')
P
)
cat > $L/npu/try/sta_$b.tcl <<T
suppress_message STA 1212; suppress_message STA 1173
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob \${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] \${l}_INVBUF_RVT_TT_nldm_220122.lib.gz \${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty \$f }
foreach f [glob -nocomplain /rams/*_TT.lib] { read_liberty \$f }
foreach m {$MAC} { read_liberty [lindex [concat [glob -nocomplain /macros/\$m/views/\${m}_TT.lib] [glob -nocomplain /macros/\$m/results/asap7/\$m/base/\${m}_typ.lib]] 0] }
set d /work/results/asap7/$b/base; read_db \$d/$st.odb; read_sdc \$d/$st.sdc
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
if {[file exists \$d/$st.spef]} { read_spef \$d/$st.spef } else { estimate_parasitics -placement }
puts "=== answers"
$q
T
docker run --rm --name npu_sta_$b --cpus 1 --cpu-shares 16384 --memory ${MEM:-1800}m -v $d:/work:ro -v $L/npu/try:/t:ro ${RAMS:+-v $RAMS:/rams:ro} $VOL openroad/orfs:latest bash -lc "cd /OpenROAD-flow-scripts/flow && source ../env.sh >/dev/null 2>&1; openroad -exit -no_splash /t/sta_$b.tcl" 2>&1 | tee $L/npu/try/sta_$b.log | sed -n '/=== answers/,$p'
