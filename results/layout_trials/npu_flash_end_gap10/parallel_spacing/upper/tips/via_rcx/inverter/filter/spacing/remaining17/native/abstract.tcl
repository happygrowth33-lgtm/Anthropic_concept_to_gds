# Use the occupied routing layers for the parent obstructions.
read_db /tmp/metal/6_final.odb
set top [ord::get_db_block]
if {[$top getName] ne "npu_flash_end" || [llength [$top getInsts]] != 358761 ||
    [llength [$top getBTerms]] != 6595 || [llength [$top getNets]] != 29430 ||
    ![design_is_routed]} {error "incomplete flash database"}
write_abstract_lef -bloat_occupied_layers /work/npu_flash_end.lef
puts "FLASH_LEF_OK"
