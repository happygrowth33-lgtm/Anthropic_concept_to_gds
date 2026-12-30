# Additional recovery point after initial FastRoute and before repair_design.
# Leave database, clock, physical constraints and ORFS post-processing unchanged.
write_db /work/before.odb
write_guides /work/before.guide
write_sdc /work/before.sdc
puts "FLASH_BEFORE_REPAIR [llength [[ord::get_db_block] getInsts]]"
report_worst_slack -max -digits 4
report_worst_slack -min -digits 4
report_tns -max -digits 4
report_tns -min -digits 4
puts "FLASH_BEFORE_DONE"
