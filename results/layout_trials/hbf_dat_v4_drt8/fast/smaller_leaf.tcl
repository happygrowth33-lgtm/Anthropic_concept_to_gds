# Only the SRAM leaf shared by u_there, u_flist, and u_info is changed here.
proc replace_ram_leaf {} {
    set top [ord::get_db_block]
    set inst [$top findInst clkbuf_leaf_2_clk]
    set from [$inst getMaster]
    set to [[ord::get_db] findMaster BUFx12f_ASAP7_75t_R]
    if {[$from getName] ne "BUFx16f_ASAP7_75t_R" || [$from getWidth]!=1188 ||
        [$to getWidth]!=972 || [$to getHeight]!=270 || [$inst getOrient] ne "MX" ||
        [$inst getLocation] ne {40770 82890}} {error "wrong master or position"}
    foreach p {A Y VDD VSS} {set before($p) [[$inst findITerm $p] getNet]}
    if {[$before(A) getName] ne "tree34047" || [$before(Y) getName] ne "clknet_leaf_2_clk" ||
        [llength [$before(Y) getITerms]]!=4} {error "unexpected clock tree"}
    $inst swapMaster $to
    if {[$inst getMaster] ne $to || [$inst getLocation] ne {40770 82890} ||
        [$inst getOrient] ne "MX"} {error "unexpected move"}
    foreach p {A Y VDD VSS} {
        if {[[$inst findITerm $p] getNet] ne $before($p)} {error "pin change at $p"}
    }
    if {![design_is_routed] || [llength [$top getInsts]]!=100181 ||
        [llength [$top getNets]]!=94825} {error "lost connectivity"}
    check_placement
    puts "LEAF_EDIT [$inst getName] [$from getName] [$to getName] [$inst getLocation] [$inst getOrient]"
}
replace_ram_leaf
