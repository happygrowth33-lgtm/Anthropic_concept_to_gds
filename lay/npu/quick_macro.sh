#!/bin/bash
# quick_macro.sh <run> ...: outline and times (TT, wires estimated) of a hard macro that has its clock tree but no routing yet, as a folder that MACROS can name:
# lay/npu/outl/<block>. For the FIRST PHASE of the block above only; the final layout needs the finished macro: add that block again with the run's name in MACROS.
S=${SCRATCH:-$S}; L=$S/lay
for r in "$@"; do
  b=${r%%_asap7*}; o=$L/npu/outl/$b/results/asap7/$b/base; mkdir -p "$o"
  cat > "$o/make.tcl" <<T
suppress_message STA 1212; suppress_message STA 1173
set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob \${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] \${l}_INVBUF_RVT_TT_nldm_220122.lib.gz \${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty \$f }
read_db /work/4_cts.odb; read_sdc /work/4_cts.sdc
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl; estimate_parasitics -placement
write_abstract_lef -bloat_occupied_layers /o/$b.lef
write_timing_model -library_name $b /o/${b}_typ.lib
T
  docker run --rm --name npu_quick_$b --cpus 1 --cpu-shares 16384 --memory 1000m -v $L/runs/$r/results/asap7/$b/base:/work:ro -v "$o":/o openroad/orfs:latest \
    bash -lc "cd /OpenROAD-flow-scripts/flow && source ../env.sh >/dev/null 2>&1; openroad -no_splash -exit /o/make.tcl" 2>&1 | grep -v "^\[INFO" | tail -3
  ls -la "$o" | awk 'NR>3{print $5,$9}' | tr '\n' ' '; grep -c "^  PIN" "$o/$b.lef"; grep "SIZE" "$o/$b.lef"
done
