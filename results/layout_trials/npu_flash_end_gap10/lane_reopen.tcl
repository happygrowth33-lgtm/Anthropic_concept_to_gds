# Read the selected CTS placement and independently follow the two modified clock branches.
read_db /work/lane_clock.odb
set block [ord::get_db_block]
if {[$block getName] ne "npu_flash_end" || [llength [$block getInsts]]!=38290} {error "wrong top or cell count"}
set n 0
foreach index {0 3} {
  set stem [[[$block findInst cp_t_lane$index] findITerm Y] getNet]
  foreach step {1 2 3} {
    if {[$stem getSigType] ne "CLOCK" || [llength [$stem getITerms]]!=2 || [llength [$stem getBTerms]]} {error "invalid clock fanout"}
    set ins {}
    foreach it [$stem getITerms] { if {[$it isInputSignal]} {lappend ins $it} }
    if {[llength $ins]!=1} {error "wrong clock destination"}
    set cell [[lindex $ins 0] getInst]
    if {$step==3} {
      if {[$cell getName] ne [dict get {0 cp_d_lane0_136 3 cp_d_lane3_153} $index]} {error "changed target"}
      puts "CHECKED_END $index [$cell getName]"
    } else {
      set expected [format "extra_clk_%s_%s*" $index $step]
      if {![string match $expected [$cell getName]] || [$cell getPlacementStatus] ne "PLACED"} {error "missing buffer"}
      if {![string match BUFx*ASAP7_75t_R [[$cell getMaster] getName]]} {error "wrong kind"}
      set stem [[$cell findITerm Y] getNet]
      puts "CHECKED_BUFFER [$cell getName] [[$cell getMaster] getName] [$cell getLocation] [$cell getOrient]"
      foreach rail {VDD VSS} {
        set t [$cell findITerm $rail]
        if {$t eq "NULL" || [$t getNet] eq "NULL" || [[$t getNet] getName] ne $rail} {error "power pin $rail"}
      }
      incr n
    }
  }
}
if {$n!=4} {error "missing clock changes"}
puts "FLASH_REOPENED $n [llength [$block getInsts]]"
if {[info exists ::env(CHECK_PLACEMENT)]} {
 check_placement -placeable -verbose
 puts "FLASH_PLACEMENT_OK"
}
