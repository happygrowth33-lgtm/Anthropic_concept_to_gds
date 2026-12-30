# Read the guide-model checkpoint in a clean OpenROAD process.
set source_db /tmp/mac/guided.odb
set constraints /tmp/sdc/mac.sdc
set rc_mode -global_routing
set fp [open /tmp/design/timing.tcl]
set text [read $fp]
close $fp
set text [string map [list {read_db $source_db} {
    read_db $source_db
    set total 0
    foreach net [[ord::get_db_block] getNets] {
        if {[$net getWire] ne "NULL"} {error "unexpected fixed wire"}
        incr total [llength [$net getGuides]]
    }
    if {$total!=458436} {error "guides $total"}
    puts "GRT_MODEL $total"
}] $text]
eval $text
