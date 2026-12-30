# Record the actual NDR binding and width/spacing on M4 in this two-bank database.
read_db /tmp/input/5_1_grt.odb
set db [ord::get_db_block]
if {[$db getName] ne "npu_hbm_end" || [$db getDbUnitsPerMicron]!=1000} {error "unexpected design"}
set clock [$db findNet clknet_1_1_0_clk_regs]
if {$clock eq "NULL" || [llength [$clock getITerms]]!=5} {error "clock not found"}
write_def /work/grt.def
puts "PAIR_RULE_DUMPED"
