# Load the exact header, rows, and all instances, without signal routing.
read_lef /OpenROAD-flow-scripts/flow/platforms/asap7/lef/asap7_tech_1x_201209.lef
read_lef /OpenROAD-flow-scripts/flow/platforms/asap7/lef/asap7sc7p5t_28_R_1x_220121a.lef
foreach name {npu_rd_lane npu_link_host ucie_adapter_wrap} {read_lef /macros/$name.lef}
read_def /tmp/placement.def
set b [ord::get_db_block]
if {[$b getName] ne "npu_flash_end" || [llength [$b getInsts]]!=358802 || [llength [$b getRows]]!=$::env(ROWS)} {error "unexpected floorplan"}
check_placement -verbose
puts "DRIVE_PLACED 358802"
