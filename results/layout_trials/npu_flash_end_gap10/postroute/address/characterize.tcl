# Use exactly the project setup, hold, transition, load, model generation and pin checks.
# Cut before the separate 30 fF / extra uncertainty and power diagnostics.
set fh [open /proj/flow/signoff.tcl r]
set ref [read $fh]
close $fh
set stop [string first {# Edges at our output pins with 30 fF} $ref]
if {$stop<0 || [string first {write_timing_model} $ref]<0 || [string first {say setup_pins_rule_ps} $ref]>=$stop} {error "unexpected project script"}
eval [string range $ref 0 [expr {$stop-1}]]
if {$block ne "npu_rd_lane" || $check_ps!=1000 || [llength [[ord::get_db_block] getInsts]]!=142467 || ![design_is_routed]} {error "design changed"}
puts "ADDRESS_LIB_DONE $corner"
if {$corner eq "TT"} {
    constrain $check_ps $latency
    set ff [open /tmp/postroute/lane_probe.tcl r]
    set probe [read $ff]
    close $ff
    set j [string first {set pin [get_ports} $probe]
    if {$j<=0} {error "no load sweep"}
    eval [string range $probe $j end]
}
puts "ADDRESS_STA_DONE $corner"
