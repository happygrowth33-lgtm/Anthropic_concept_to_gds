# What a neighbour of hbf_rd_core has to know, for every group of pins and relative to the edge at the clock pin: inputs: stable from <setup> before the edge until <hold> after it
# (setup negative: the signal may still come that much after the edge); outputs: valid from <latest> on, old value until <earliest>. The outputs drive 30 fF, input edges 60 ps.
# DB=<path without .odb>, CORNER. ROUTED=<spef> takes the wires of the finished layout, otherwise they are estimated from the places.
set corner $::env(CORNER); set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_$corner.lib }
foreach f [glob /rams/*_$corner.lib] { read_liberty $f }
read_db $::env(DB).odb; create_clock -name clk -period 1000 [get_ports clk]; set_propagated_clock [get_clocks clk]
set_input_delay 0 -clock clk [all_inputs -no_clocks]; set_output_delay 0 -clock clk [all_outputs]; set_load 30 [all_outputs]; set_input_transition 60 [all_inputs -no_clocks]
if {[info exists ::env(ROUTED)]} { read_spef $::env(ROUTED) } else { source /flow/long_wires_rc.tcl; estimate_parasitics -placement }
array unset g; foreach p [all_inputs -no_clocks] { regsub -all {[\[\]\\0-9]+} [get_full_name $p] {} n; lappend g(in,$n) $p }
foreach p [all_outputs] { regsub -all {[\[\]\\0-9]+} [get_full_name $p] {} n; lappend g(out,$n) $p }
set all_su -1e9; set all_co -1e9
foreach k [lsort [array names g]] {
  lassign [split $k ,] dir n; array unset v
  foreach mode {max min} {
    set w [expr {$dir eq "in" ? [find_timing_paths -from $g($k) -path_delay $mode] : [find_timing_paths -to $g($k) -path_delay $mode]}]
    if {[llength $w] == 0} { set v($mode) "-"; continue }
    set s [get_property [lindex $w 0] slack]; set v($mode) [expr {$dir eq "in" ? ($mode eq "max" ? 1000 - $s : -$s) : ($mode eq "max" ? 1000 - $s : $s)}]
  }
  set f [lmap m {max min} { expr {$v($m) eq "-" ? "-" : [format %.0f $v($m)]} }]
  puts "PINS $corner $dir $n [llength $g($k)] [join $f { }]"
}
set lat {}; foreach i [[ord::get_db_block] getInsts] { set m [[$i getMaster] getName]; if {[string match DFF* $m] || [$i isBlock]} { foreach t [$i getITerms] { if {[[$t getMTerm] getName] in {CLK clk} && [$t getNet] ne "NULL"} {
  set p [get_pins -quiet [$i getName]/[[$t getMTerm] getName]]; if {$p ne ""} { catch { lappend lat [get_property $p actual_max_arrival_rise] } } } } } }
if {[llength $lat]} { set lat [lsort -real $lat]; puts "PINS $corner clock of [llength $lat] registers and macros: first [lindex $lat 0] middle [lindex $lat [expr {[llength $lat] / 2}]] last [lindex $lat end]" }
exit
