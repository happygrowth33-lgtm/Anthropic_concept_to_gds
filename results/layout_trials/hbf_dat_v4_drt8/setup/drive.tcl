# Independent trial with the write-address 0 hold repair and two wider buffers.
source /tmp/delay.tcl
proc trial_drive {} {
    set db [ord::get_db]
    set top [ord::get_db_block]
    set target [$db findMaster BUFx16f_ASAP7_75t_R]
    foreach {name x y} {place25041 101250 94500 place25038 106380 637740} {
        set inst [$top findInst $name]
        set source [$inst getMaster]
        if {[$inst getLocation] ne [list $x $y] || [$inst getOrient] ne "R0" ||
            [$source getName] ne "BUFx12f_ASAP7_75t_R" ||
            [$source getWidth]!=972 || [$target getWidth]!=1188 || [$target getHeight]!=270} {
            error "unexpected placement $name"
        }
        foreach term {A Y VDD VSS} {set prev($term) [[$inst findITerm $term] getNet]}
        $inst swapMaster $target
        if {[$inst getMaster] ne $target || [$inst getLocation] ne [list $x $y] || [$inst getOrient] ne "R0"} {error "move $name"}
        foreach term {A Y VDD VSS} {
            if {[[$inst findITerm $term] getNet] ne $prev($term)} {error "pin change $name $term"}
        }
        puts "DRIVE_EDIT $name [$source getName] [$target getName] $x $y"
    }
    if {![design_is_routed] || [llength [$top getInsts]]!=100181 || [llength [$top getNets]]!=94825} {error "connectivity"}
    check_placement
    puts "DRIVE_PLACED"
}
trial_drive
