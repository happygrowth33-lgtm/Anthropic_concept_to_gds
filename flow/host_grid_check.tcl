source /proj/flow/strap_ends.tcl
puts "Host M5 extensions: [strap_ends]"
if {[strap_ends 0]} { error "Host strap still ends short of the enclosure" }
