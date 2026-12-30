read_lef /OpenROAD-flow-scripts/flow/platforms/asap7/lef/asap7_tech_1x_201209.lef
read_def /tmp/trial.def
set b [ord::get_db_block]
if {[$b getName] ne "trial" || [llength [$b getNets]] ni {453 454} || [$b getDbUnitsPerMicron]!=1000} {error "invalid DEF route sample"}
foreach n [$b getNets] {
    if {[$n getWire] eq "NULL"} {error "missing [$n getName]"}
}
write_db /work/trial.odb
write_def /work/reloaded.def
puts "DEF_READBACK [llength [$b getNets]]"
