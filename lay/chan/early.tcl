# Model of a core that has its clock tree but no routes yet, at one corner: called by early.sh. As flow/signoff.tcl, wires estimated from the placement.
set b $::env(BLOCK); set corner $::env(CORNER); set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_$corner.lib }
foreach f [glob -nocomplain /rams/*_$corner.lib] { read_liberty $f }
read_db /in/results/asap7/$b/base/4_1_cts.odb
source [expr {[info exists ::env(RC)] ? $::env(RC) : "/OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl"}]
proc constrain {latency} {
  set ::env(DESIGN_NAME) $::env(BLOCK); set ::env(CLK_PS) 1000; set ::env(IO_LATENCY) $latency
  uplevel #0 source /proj/flow/constraint.sdc; set_propagated_clock [get_clocks clk]; set_input_transition 40 [all_inputs]
}
constrain 0; estimate_parasitics -placement
with_output_to_variable tree { report_clock_latency -include_internal_latency -clocks clk }
set lat 0; if {[regexp {([\d.]+)\s+([\d.]+) latency} $tree -> x y]} { set lat [format %.1f [expr {($x + $y) / 2}]] }
constrain $lat
puts "EARLY $b $corner: clock tree $x .. $y ps, set-up [format %.1f [worst_slack -max]], hold [format %.1f [worst_slack -min]] ps at 1000 ps, 200 ps left at the pins (or the block's own budgets)"
with_output_to_variable m { report_clock_min_period -clocks clk }
if {[regexp {period_min = ([\d.]+) fmax = ([\d.]+)} $m -> x y]} { puts "EARLY $b $corner: between its own registers $x ps, $y MHz" }
set_clock_latency -source 0 [all_clocks]
write_timing_model -library_name ${b}_$corner /out/views/${b}_$corner.lib
if {$corner eq "TT"} { write_abstract_lef -bloat_occupied_layers /out/results/asap7/$b/base/$b.lef }
exit
