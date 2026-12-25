# Clock pins of all macros and memories: instance, centre of the pin, box of the block
set block 0; read_db /work/results/asap7/hbf_rd_core/base/3_place.odb; set block [ord::get_db_block]
foreach i [$block getInsts] { if {[$i isBlock]} { set t [$i findITerm clk]; set b [$t getBBox]; set c [$i getBBox]
  puts [format "PIN %-46s %7.2f %8.2f   box %7.2f %8.2f %7.2f %8.2f  %s" [string map {\\ {}} [$i getName]] [expr {([$b xMin]+[$b xMax])/2000.0}] [expr {([$b yMin]+[$b yMax])/2000.0}] [expr {[$c xMin]/1000.0}] [expr {[$c yMin]/1000.0}] [expr {[$c xMax]/1000.0}] [expr {[$c yMax]/1000.0}] [[$i getMaster] getName]] } }
set b [[$block findBTerm clk] getBBox]; puts "PIN port clk [expr {[$b xMin]/1000.0}] [expr {[$b yMin]/1000.0}] [expr {[$b xMax]/1000.0}] [expr {[$b yMax]/1000.0}]"
foreach m {BUFx24_ASAP7_75t_R BUFx16f_ASAP7_75t_R BUFx12f_ASAP7_75t_R HB4xp67_ASAP7_75t_R BUFx4f_ASAP7_75t_R} { puts "PIN $m [expr {[[[ord::get_db] findMaster $m] getWidth] / 1000.0}]" }
exit
