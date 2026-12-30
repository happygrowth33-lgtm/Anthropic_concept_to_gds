# Same extracted timing and shifted clock constraints as the original measured block.
source /tmp/window.tcl
set adapter [get_cells u_adapter]
if {[llength $adapter]!=1} {error "adapter not found"}
foreach mode {max min} {
    foreach {label a b} [list adapter_to_link $adapter $link link_to_adapter $link $adapter] {
        puts "ADAPTER_PATH $label $mode"
        report_checks -from $a -to $b -path_delay $mode -format full_clock_expanded -fields {slew cap fanout} -digits 4
    }
}
puts "GATE_CHECK"
report_checks -from $link -to [get_pins _14340_/ENA] -path_delay max -format full_clock_expanded -fields {slew cap fanout} -digits 4
set first [string first {proc over_limit} $original]
set last [string first {say registers} $original $first]
if {$first<1 || $last<=$first} {error "check script changed"}
eval [string range $original $first [expr {$last-1}]]
puts "TRUNK_TIMING $corner"
