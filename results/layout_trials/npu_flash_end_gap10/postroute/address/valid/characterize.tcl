source /tmp/postroute/address/characterize.tcl
if {$corner eq "TT"} {
    set valid [get_ports wr_v_o]
    if {[llength $valid]!=1} {error "wrong write valid port"}
    foreach load {4.9558 20.7 23.3517} {
        set_load $load $valid
        foreach mode {max min} {
            puts "WRITE_VALID $load $mode"
            report_checks -from [get_clocks clk] -to $valid -path_delay $mode -format full_clock_expanded -fields {slew cap fanout} -digits 3
        }
    }
}
puts "VALID_MODEL_DONE $corner"
