# The horizontal M8 rails form four rows of supply islands. Join adjacent
# rows with M7 in the channels beside the spines and at the ends of the
# trunk. Leave all macro pins and the M8 interface to the parent intact.
proc tile_supply {block name} {
  set net [$block findNet $name]
  set m7 [[ord::get_db_tech] findLayer M7]
  set via [$block findVia v7_bars_288_480]
  if {$via eq "NULL" || [$block getDbUnitsPerMicron] != 1000} {
    error "attn_tile requires the 288 by 480 nm V7 bars"
  }
  set turns {}
  set spines {}
  foreach inst [$block getInsts] {
    set b [$inst getBBox]
    switch [[$inst getMaster] getName] {
      attn_turn { lappend turns [list [$b xMin] [$b yMin] [$b xMax] [$b yMax]] }
      attn_spine { lappend spines [$b xMax]; set lo [$b yMin]; set hi [$b yMax] }
      attn_trunk { set top [$b yMin]; set left [$b xMin]; set right [$b xMax] }
    }
  }
  # pdngen removes unconnected stripes. Use the actual full-width rails.
  set rows {}
  foreach wire [$net getSWires] {
    foreach box [$wire getWires] {
      if {[$box isVia] || [[$box getTechLayer] getName] ne "M8"} { continue }
      if {[$box xMin] > $left || [$box xMax] < $right || [$box yMax] - [$box yMin] != 480} { continue }
      lappend rows [expr {[$box yMin] + 240}]
    }
  }
  set rows [lsort -integer $rows]
  set extra [odb::dbSWire_create $net ROUTED]
  foreach {seam edge} [list bottom $lo top $hi trunk $top] {
    set i [lsearch -integer -sorted -bisect $rows $edge]
    if {$i < 0 || $i + 1 == [llength $rows]} { error "missing $name rails at $seam" }
    set y0 [lindex $rows $i]
    set y1 [lindex $rows [expr {$i + 1}]]
    if {$y1 - $y0 > 12000} { error "unexpected $name rail pitch at $seam" }
    if {$seam eq "trunk"} {
      # 540 nm clear of M7 obstructions at each end of the trunk.
      set sites [list [expr {$name eq "VDD" ? $left + 270 : $right - 270}]]
    } else {
      # Two 288 nm stripes and three 96 nm spaces fit in each 864 nm channel.
      set sites {}
      foreach x $spines { lappend sites [expr {$x + ($name eq "VDD" ? 240 : 624)}] }
    }
    set count 0
    foreach x $sites {
      set free 1
      foreach rect $turns {
        lassign $rect l b r t
        if {$l < $x + 240 && $r > $x - 240 && $b < $y1 + 432 && $t > $y0 - 432} {
          set free 0
          break
        }
      }
      if {!$free} { continue }
      odb::dbSBox_create $extra $m7 [expr {$x - 144}] [expr {$y0 - 336}] [expr {$x + 144}] [expr {$y1 + 336}] STRIPE
      foreach y [list $y0 $y1] { odb::dbSBox_create $extra $via $x $y STRIPE }
      incr count
    }
    if {$count == 0} { error "no M7 bridge for $name at $seam" }
    puts "attn_tile $name $seam bridges $count"
  }
}
foreach supply {VDD VSS} { tile_supply [ord::get_db_block] $supply }
