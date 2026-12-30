# Read only the filled two-bank layout. Use ORFS default occupied-layer obstructions.
read_db /tmp/metal/6_final.odb
set top [ord::get_db_block]
if {[$top getName] ne "npu_hbm_end" || [llength [$top getInsts]] != 65916 ||
    [llength [$top getBTerms]] != 10058 || ![design_is_routed]} {error "invalid pair layout"}
write_abstract_lef -bloat_occupied_layers /work/npu_hbm_end.lef
puts "PAIR_LEF_OK"
