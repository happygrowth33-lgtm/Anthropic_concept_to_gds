# Smoke test on the exported Liberty view. Use a new process per corner.
set name npu_hbm_end
set libname [file rootname [file tail $::env(VIEW_LIB)]]
read_liberty $::env(VIEW_LIB)
set cell [get_lib_cells "$libname/$name"]
if {[llength $cell] != 1} {error "missing cell in $libname"}
set ports [get_lib_pins "$libname/$name/*"]
set names {}
foreach p $ports {
    set n [get_property $p name]
    lappend names $n
}
puts "LIB_PINS $libname [llength $names]"
foreach n [lsort $names] {puts "MODEL_PIN $n"}
puts "LIB_READ_OK $libname"
