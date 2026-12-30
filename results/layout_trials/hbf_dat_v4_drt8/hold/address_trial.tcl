# Reject any changed location or pin map, including power connections.
source /tmp/delay.tcl
source /tmp/addresses.tcl
proc screen_address {cells} {
    set b [ord::get_db_block]
    set next [[ord::get_db] findMaster HB2xp67_ASAP7_75t_R]
    if {[llength $cells]!=42} {error "expected seven buffer records"}
    foreach {name x y orient input output} $cells {
        set inst [$b findInst $name]
        set old [$inst getMaster]
        if {[$inst getLocation] ne [list $x $y] || [$inst getOrient] ne $orient ||
            [$old getName] ne "BUFx2_ASAP7_75t_R" ||
            [$old getWidth]!=[$next getWidth] || [$old getHeight]!=[$next getHeight]} {error "unexpected site $name"}
        foreach term {A Y VDD VSS} {set prev($term) [[$inst findITerm $term] getNet]}
        foreach term {A Y} wanted [list $input $output] {
            if {[string map [list "\\" ""] [$prev($term) getName]] ne $wanted} {error "wrong net $name $term"}
        }
        $inst swapMaster $next
        if {[$inst getMaster] ne $next || [$inst getLocation] ne [list $x $y] || [$inst getOrient] ne $orient} {error "move $name"}
        foreach term {A Y VDD VSS} {
            if {[[$inst findITerm $term] getNet] ne $prev($term)} {error "pin change $name $term"}
        }
        puts "ADDRESS_EDIT $name $x $y $orient"
    }
    if {![design_is_routed] || [llength [$b getInsts]]!=100181 || [llength [$b getNets]]!=94825} {error "connectivity"}
    check_placement
    puts "ADDRESS_PLACED"
}
screen_address $address_cells
