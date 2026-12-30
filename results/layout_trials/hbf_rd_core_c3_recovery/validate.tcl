read_db design/hbf_rd_core.odb
set top [ord::get_db_block]
if {[$top getName] ne "hbf_rd_core" || [llength [$top getInsts]] != 169254 || [llength [$top getNets]] != 122563 || [llength [$top getBTerms]] != 6829} {error "unexpected checkpoint"}
check_placement -placeable -verbose
puts "PLACEMENT_OK"
