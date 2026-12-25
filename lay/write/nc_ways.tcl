# Set-up and clock at some pins of hbf_dat on the clock tree step, wires estimated: the ways that chan asked for (nc_*), nr_ready, mp_valid, ck_th
source $::env(SCRIPTS_DIR)/load.tcl
load_stage_input $::env(STAGE)
source $::env(PLATFORM_DIR)/setRC.tcl; set_propagated_clock [all_clocks]; estimate_parasitics -placement
foreach p $::env(PINS) {
  set port [get_ports $p]; set in [expr {[get_property $port direction] eq "input"}]
  foreach d {max min} {
    set e [lindex [if {$in} { find_timing_paths -path_delay $d -from $port } else { find_timing_paths -path_delay $d -to $port }] 0]
    if {$e eq ""} { puts "WAY $p $d: none"; continue }
    puts "WAY $p $d: slack [format %.1f [get_property $e slack]] from [get_full_name [get_property $e startpoint]] to [get_full_name [get_property $e endpoint]]"
  }
}
exit
