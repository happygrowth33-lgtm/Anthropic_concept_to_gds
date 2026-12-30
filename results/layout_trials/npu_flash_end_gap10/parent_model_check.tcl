# Read a generated ORFS macro abstract in a fresh process.
set name $::env(BLOCK)
read_liberty $::env(VIEW_LIB)
if {[llength [get_lib_cells $name/$name]]!=1} {error "wrong macro library"}
set pins [get_lib_pins "$name/$name/*"]
puts "PINS $name [llength $pins]"
foreach p $pins {puts "PIN [get_property $p name]"}
puts "LIB_READ_OK"
