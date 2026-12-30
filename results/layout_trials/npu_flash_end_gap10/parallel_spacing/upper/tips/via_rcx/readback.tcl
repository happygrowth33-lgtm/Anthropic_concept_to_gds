set c $::env(CORNER)
if {$c ni {TT SS FF}} { error "wrong corner" }
read_liberty /tmp/model.lib
set root npu_flash_end_$c/npu_flash_end
if {[llength [get_lib_cells $root]] != 1} {error "missing model"}
set ports [get_lib_pins $root/*]
set n [llength $ports]
puts "LIBERTY_PINS $c $n"
if {$n<6595} {error "incomplete Liberty"}
foreach p $ports {
  puts "LIB_PORT [get_full_name $p]"
}
puts "LIBERTY_LOADED $c $n"
