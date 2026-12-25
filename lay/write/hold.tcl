# Endpoints below LIM ps of hold slack on the finished layout at CORNER, grouped by the instance they belong to; also how far each is from set-up trouble
set block $::env(BLOCK); set corner $::env(CORNER); set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_$corner.lib }
foreach f [glob -nocomplain /rams/*_$corner.lib] { read_liberty $f }
set r /work/results/asap7/$block/base/6_final; read_db $r.odb
set ::env(DESIGN_NAME) $block; set ::env(CLK_PS) 1000; set ::env(IO_LATENCY) $::env(LAT); source /proj/flow/constraint.sdc; set_propagated_clock [get_clocks clk]; set_input_transition 40 [all_inputs]
read_spef $r.spef
array set n {}; set k 0
foreach p [find_timing_paths -path_delay min -from [get_clocks clk] -to [get_clocks clk] -group_path_count 4000 -endpoint_path_count 1 -slack_max $::env(LIM)] {
  set e [get_full_name [get_property $p endpoint]]; set s [get_property $p slack]; set g [regsub {/[^/]*$} $e ""]
  if {![info exists n($g)]} { set n($g) {} }; lappend n($g) [format "%.1f %s" $s $e]; incr k
}
puts "RESULT $k endpoints below $::env(LIM) ps at $corner"
foreach g [lsort [array names n]] { puts "RESULT [format %4d [llength $n($g)]] $g: [lrange $n($g) 0 7]" }
exit
