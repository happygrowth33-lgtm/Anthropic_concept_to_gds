# At the right edge metal 4, exactly at the heights of the blocks' pins, long enough for a via from metal 5: the tracks of a mirrored block lie
# between those of the spine. At the upper edge the pins of npu_flash_end. Clock and reset of the strip come from above (level 4) on metal 7.
source /proj/flow/npu_spine_places.tcl
set sp_top [ord::dbu_to_microns [[[ord::get_db_block] getDieArea] yMax]]
proc sp_put {name layer x0 y0 x1 y1} {
  set b [[ord::get_db_block] findBTerm $name]
  foreach old [$b getBPins] { odb::dbBPin_destroy $old }
  set p [odb::dbBPin_create $b]
  odb::dbBox_create $p [[ord::get_db_tech] findLayer $layer] {*}[lmap v [list $x0 $y0 $x1 $y1] { ord::microns_to_dbu [format %.3f $v] }]
  $p setPlacementStatus FIRM
}
foreach p [array names ::sp_pin] {
  set y $::sp_pin($p)
  if {$p eq "ck_f"} { sp_put $p M7 3.008 [expr {$sp_top - 0.084}] 3.040 $sp_top
  } elseif {$p eq "rn_f"} { sp_put $p M5 3.360 [expr {$sp_top - 0.084}] 3.384 $sp_top
  } else { sp_put $p M4 4.860 [expr {$y - 0.012}] 5.184 [expr {$y + 0.012}] }
}
sp_put clk   M7 3.008 [expr {$::sp_root - 1}] 3.040 [expr {$::sp_root + 1}]
sp_put rst_n M7 3.648 [expr {$::sp_root - 1}] 3.680 [expr {$::sp_root + 1}]
