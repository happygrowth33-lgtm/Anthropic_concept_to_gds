puts "MONITOR_SRAM_CLOCKS"
set n 0
foreach inst [[ord::get_db_block] getInsts] {
    if {![[$inst getMaster] isBlock]} {continue}
    foreach it [$inst getITerms] {
        if {[[$it getMTerm] getName] ne "clk"} {continue}
        set p [get_pins "[$inst getName]/clk"]
        if {[llength $p]!=1} {error "invalid clock pin"}
        puts "RAM_SLEW [$inst getName] [get_property $p slew_max]"
        incr n
    }
}
if {$n!=11} {error "expected 11 RAM clock pins"}
foreach which {max min} {
    puts "WORST_INTERNAL_$which"
    report_checks -from [get_clocks clk] -to [get_clocks clk] -path_delay $which -format full_clock_expanded -fields {slew cap fanout} -digits 4
}
puts "THROUGH_CLOCK_LEAF"
report_checks -through [get_pins clkbuf_leaf_2_clk/Y] -path_delay min -format full_clock_expanded -fields {slew cap fanout} -digits 4
puts "END_SRAM_CLOCKS"
