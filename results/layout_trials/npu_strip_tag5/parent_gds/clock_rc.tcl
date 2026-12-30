# Run in a fresh OpenROAD session on a read-only file. The wrapper supplies the scoped database.
read_db /tmp/input.odb
set block [ord::get_db_block]
if {[$block getName] ne "npu_strip"} {error "unexpected block"}
set clocks 0
set wired 0
foreach net [$block getNets] {
    if {[$net getSigType] in {POWER GROUND}} {continue}
    if {[$net getWire] ne "NULL"} {incr wired}
    set name [string map [list "\\" ""] [$net getName]]
    if {![regexp {^ck_t\[[01]\]$} $name]} {continue}
    if {[$net getWire] eq "NULL" || [llength [$net getITerms]]!=2} {error "missing clock $name"}
    incr clocks
}
if {$clocks!=2 || $wired ni {2 73989}} {error "unexpected paths $clocks $wired"}
puts "RC_INPUT clocks $clocks routed $wired"
define_process_corner -ext_model_index 0 X
set_extraction_rules_file /OpenROAD-flow-scripts/flow/platforms/asap7/rcx_patterns.rules
extract_parasitics
write_spef /tmp/trial/routes.spef
puts "RC_OUTPUT clocks $clocks routed $wired"
