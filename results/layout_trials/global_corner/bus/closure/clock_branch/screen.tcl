# Screen the extracted clock loads using the routed guide parasitics. No signoff.
set corner $::env(CORNER)
set plat $::env(b)/flow/platforms/asap7
set l $plat/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] \
     ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib] {read_liberty $f}
foreach f [glob $::env(RAM_PATH)/*_$corner.lib] { read_liberty $f }
read_db $::env(EDGE_DB)
if {[info exists ::env(BRANCH_PLAN)]} {source [file join [file dirname [info script]] apply.tcl]}
if {[info exists ::env(RAM_CHANGE)]} {source [file join [file dirname [info script]] ram_apply.tcl]}
if {[info exists ::env(RAM_CHANGE)] && [file exists $::env(RAM_CHANGE)/resize.txt]} {source [file join [file dirname [info script]] ram_swap.tcl]}
if {[info exists ::env(RAM_EXTRA)]} {source [file join [file dirname [info script]] leaf_apply.tcl]}
create_clock -period 1000 -name clk [get_ports clk]
set_propagated_clock [get_clocks clk]
set_input_transition 40 [all_inputs]
source $plat/setRC.tcl
estimate_parasitics -global_routing
report_clock_latency -include_internal_latency -clocks clk -digits 4
report_check_types -max_slew -violators -digits 3
if {[info exists ::env(BRANCH_PLAN)]} {sta::report_slews [get_pins clk_edge_a_split/A];sta::report_slews [get_pins clk_edge_a_split/Y]}
foreach id {clkbuf_1_0_0_clk_regs clkbuf_3_0_0_clk_regs clkbuf_3_1_0_clk_regs clkbuf_3_2_0_clk_regs clkbuf_3_3_0_clk_regs} {
    foreach port {A Y} {
        set pin [get_pins $id/$port]
        puts "NODE $id/$port"
        if {[catch {sta::report_arrival $pin} txt]} {puts "NO_TIME $txt"}
        if {[catch {sta::report_slews $pin} txt]} {puts "NO_SLEW $txt"}
    }
}
puts "CLOCK_SCREEN $corner"
