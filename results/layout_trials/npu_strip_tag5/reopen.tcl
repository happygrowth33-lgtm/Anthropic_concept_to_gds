# Inspect the saved signal-only trial with a fresh OpenROAD. No routing overrides.
read_db $::env(TRIAL_DIR)/tag5_wires.odb
check_placement -placeable -verbose
set block [ord::get_db_block]
set paths 0
set coincident 0
set internal 0
set external 0
set spare 0
set nets 0
foreach net [$block getNets] {
    if {[$net getSigType] in {POWER GROUND}} {continue}
    set terms [$net getITerms]
    set ports [$net getBTerms]
    set count [expr {[llength $terms] + [llength $ports]}]
    if {$count < 2} {
        if {$count == 1 && [llength $terms] == 1 && [[[$net getITerms] getMTerm] getIoType] eq "OUTPUT"} {incr spare;continue}
        error "unexpected singleton [$net getName]"
    }
    if {$count != 2} {error "fanout on [$net getName]"}
    incr nets
    if {[llength $ports] == 0} {incr internal} else {incr external}
    if {[$net getWire] ne "NULL"} {incr paths;continue}
    if {[llength $terms] != 1 || [llength $ports] != 1} {error "missing wire on [$net getName]"}
    set a [[lindex $terms 0] getBBox]
    set p [lindex [[lindex [[lindex $ports 0] getBPins] 0] getBoxes] 0]
    foreach f {xMin xMax yMin yMax} {
        if {[$a $f] != [$p $f]} {error "port geometry mismatches on [$net getName]"}
    }
    set box [lindex [[lindex [[[lindex $terms 0] getMTerm] getMPins] 0] getGeometry] 0]
    if {[[$box getTechLayer] getName] ne [[$p getTechLayer] getName]} {error "port layer mismatches"}
    incr coincident
}
puts "SAVED_NETS pairs $nets internal $internal external $external wires $paths coincident $coincident unused_macro_outputs $spare"
if {$internal != 66108 || $external != 12032 || $paths + $coincident != 78140} {error "signal count mismatch"}
write_def $::env(TRIAL_DIR)/npu_strip_tag5_trial.def
puts "REOPEN_OK"
