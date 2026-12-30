# Sensitivity views. Append extractor-visible stubs within already occupied metal.
# Use identical anchors in both views. Do not export either design for tapeout.
set choice $::env(TIPS)
if {$choice ni {control candidate}} {error "select control or candidate"}
read_db /tmp/input/6_final.odb
set b [ord::get_db_block]
if {[$b getName] ne "npu_flash_end" || [llength [$b getInsts]]!=358799 || ![design_is_routed]} {error "wrong database"}
set enc [odb::dbWireEncoder]
set tech [ord::get_db_tech]
foreach m {M4 M5} {
    set lay($m) [$tech findLayer $m]
    if {[$lay($m) getWidth]!=24} {error "wrong width"}
}
set f [open /tmp/tips.tsv]
set total 0
set length 0
while {[gets $f line]>=0} {
    lassign [split $line "\t"] raw key use metal t a u v
    set net [$b findNet $raw]
    if {$net eq "NULL"} {set net [$b findNet $key]}
    if {$net eq "NULL" || [$net getSigType] ne $use} {error "missing net $raw"}
    set end [expr {$choice eq "control" ? $u : $v}]
    $enc append [$net getWire]
    $enc newPath $lay($metal) ROUTED
    if {$metal eq "M4"} {
        $enc addPoint $a $t 0
        $enc addPoint $end $t 0
    } else {
        $enc addPoint $t $a 0
        $enc addPoint $t $end 0
    }
    $enc end
    set seen([$net getId]) 1
    incr length [expr {abs($end-$a)}]
    incr total
}
close $f
if {$total!=4186 || [array size seen]!=2924 || $length!=($choice eq "control" ? 155189 : 304383)} {error "incomplete"}
puts "SENSITIVITY $choice $total $length"
write_def /work/$choice.def
define_process_corner -ext_model_index 0 X
set_extraction_rules_file /OpenROAD-flow-scripts/flow/platforms/asap7/rcx_patterns.rules
extract_parasitics
write_spef /work/$choice.spef
puts "SENSITIVITY_COMPLETE $choice"
