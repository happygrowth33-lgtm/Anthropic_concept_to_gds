# Diagnostic global-route replay only. No timing repair or admission into judged.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set lib $plat/lib/NLDM/asap7sc7p5t
source $plat/liberty_suppressions.tcl
foreach f [list {*}[glob ${lib}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] \
    ${lib}_INVBUF_RVT_TT_nldm_220122.lib.gz ${lib}_SEQ_RVT_TT_nldm_220123.lib] {read_liberty $f}
foreach run $::env(CHILDREN) {
  set b [lindex [split [string map {_asap7_ /} $run] /] 0]
  read_liberty /tmp/runs/$run/results/asap7/$b/base/${b}_typ.lib
}
set home /tmp/runs/$::env(INPUT_RUN)/results/asap7/npu_mid_core/base
read_db $home/4_cts.odb
read_sdc $home/4_cts.sdc
source $plat/setRC.tcl
set block [ord::get_db_block]
set die [$block getDieArea]
if {[$block getName] ne "npu_mid_core" || [$die xMax]!=641952 || [$die yMax]!=134784} {error "unexpected floorplan"}
check_placement -verbose
set pins [open /tmp/results/terminals.tsv w]
puts $pins "port\tlayer\tx1\ty1\tx2\ty2\tnet"
set guides 0
set count 0
foreach net [$block getNets] {incr guides [llength [$net getGuides]]}
if {$guides!=0} {error "stale routing guides in CTS input"}
foreach term [$block getBTerms] {
    if {[$term getSigType] in {POWER GROUND}} {continue}
    foreach p [$term getBPins] {foreach s [$p getBoxes] {
      puts $pins "[$term getName]\t[[$s getTechLayer] getName]\t[$s xMin]\t[$s yMin]\t[$s xMax]\t[$s yMax]\t[[$term getNet] getName]"
      incr count
    }}
}
close $pins
set m [open /tmp/results/macros.tsv w]
puts $m "macro\tname\tx1\ty1\tx2\ty2"
foreach i [$block getInsts] {
  if {![$i isBlock]} {continue}
  set bb [$i getBBox]
  puts $m "[[$i getMaster] getName]\t[$i getName]\t[$bb xMin]\t[$bb yMin]\t[$bb xMax]\t[$bb yMax]"
}
close $m
puts "MID_INPUT instances=[llength [$block getInsts]] guides=$guides pins=$count"
set ::env(MIN_ROUTING_LAYER) M2
set ::env(MAX_ROUTING_LAYER) M7
set ::env(MIN_CLK_ROUTING_LAYER) M4
set ::env(ROUTING_LAYER_ADJUSTMENT) 0.25
source $plat/fastroute.tcl
puts "MID_PIN_ACCESS [clock seconds]"
pin_access
puts "MID_ROUTE [clock seconds]"
# Keep the original six routing layers. Compare at iteration five. Allow writing
# congestion data for this measurement only. No success tag or signoff checkpoint.
global_route -congestion_report_file /tmp/results/congestion.rpt \
   -congestion_iterations 5 -congestion_report_iter_step 5 -allow_congestion -verbose
write_guides /tmp/results/trial.guide
puts "MID_MEASURED [clock seconds]"
