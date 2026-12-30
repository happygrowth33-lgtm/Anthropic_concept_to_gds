# Isolated trial, never write over the routed input or publish this as a finished block.
proc write_address_delay {} {
    set b [ord::get_db_block]
    if {[$b getName] ne "hbf_dat" || [llength [$b getInsts]]!=100181 ||
        [llength [$b getNets]]!=94825 || ![design_is_routed]} {error "unexpected source"}
    set inst [$b findInst hold40648]
    set old [$inst getMaster]
    set next [[ord::get_db] findMaster HB2xp67_ASAP7_75t_R]
    if {[$old getName] ne "BUFx2_ASAP7_75t_R" || [$inst getLocation] ne {37962 86670} ||
        [$inst getOrient] ne "MX" || [$next getWidth]!=[$old getWidth] ||
        [$next getHeight]!=[$old getHeight]} {error "unexpected hold buffer"}
    foreach p {A Y VDD VSS} {
        set wires($p) [[$inst findITerm $p] getNet]
    }
    if {[$wires(A) getName] ne "_000496_" || [$wires(Y) getName] ne "net40649"} {error "signal mismatch"}
    $inst swapMaster $next
    if {[$inst getLocation] ne {37962 86670} || [$inst getOrient] ne "MX" || [$inst getMaster] ne $next} {error "placement mismatch"}
    foreach p {A Y VDD VSS} {
        if {[[$inst findITerm $p] getNet] ne $wires($p)} {error "reconnected $p"}
    }
    if {![design_is_routed] || [llength [$b getInsts]]!=100181 || [llength [$b getNets]]!=94825} {error "routing mismatch"}
    check_placement
    puts "SWAP_VERIFIED [$inst getName] [$old getName] [$next getName] [$inst getLocation] [$inst getOrient]"
}
read_db /tmp/test.odb
write_address_delay
