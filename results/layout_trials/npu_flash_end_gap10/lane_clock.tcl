# Delay the two clock branches in separate in-memory trials.
set fh [open /tmp/code/lane_sta.tcl r]
set text [read $fh]
close $fh
set pos [string first {set_propagated_clock [get_clocks clk]} $text]
if {$pos < 0} {error "missing sta stage"}
eval [string range $text 0 [expr {$pos-1}]]
if {$variant ne "r2"} {error "use the R2 read lane views"}
set n0 $::env(DELAY0)
set n3 $::env(DELAY3)
if {$n0 ni {0 1 2 3} || $n3 ni {0 1 2 3}} {error "clock trial"}
set master BUFx4f_ASAP7_75t_R
set db_block $block
array set taken {}
foreach i [$db_block getInsts] { if {[[$i getMaster] isCoreAutoPlaceable] || [[$i getMaster] getType] eq "CORE_WELLTAP"} { set b [$i getBBox]; lappend taken([$b yMin]) [list [$b xMin] [$b xMax]] } }
set rows {}; foreach row [$db_block getRows] { set b [$row getBBox]; if {[$b yMin]<50000 || [$b yMax]>77760} {continue}; lappend rows [list [$b yMin] [$b xMin] [$b xMax] [$row getOrient] [[$row getSite] getWidth]] }
proc place_near {inst x y dx dy} {                                     ;# nearest gap to the pin at x, y; the way to the driver at dx, dy counts half
  global rows taken; set w [[$inst getMaster] getWidth]; set best ""; set h [[$inst getMaster] getHeight]
  foreach row $rows {
    lassign $row ry x1 x2 orient site; if {$best ne "" && abs($ry - $y) >= [lindex $best 0]} { continue }
    set at $x1; set busy [expr {[info exists taken($ry)] ? [lsort -integer -index 0 $taken($ry)] : {}}]; lappend busy [list $x2 $x2]
    foreach b $busy {
      lassign $b b1 b2; if {$b1 > $x2} { set b1 $x2 }
      if {$b1 - $at >= $w} {                                           ;# place in this gap that is nearest to the pin, on the sites of the row
        set p [expr {max($at, min($b1 - $w, $x - $w / 2))}]; set p [expr {$x1 + ($p - $x1) / $site * $site}]; if {$p < $at} { incr p $site }
        if {$p + $w <= $b1} {
          set far [expr {abs($p - $x) + abs($ry - $y) + (abs($p - $dx) + abs($ry - $dy)) / 2}]
          if {$best eq "" || $far < [lindex $best 0]} { set best [list $far $p $ry $orient] }
        }
      }
      if {$b2 > $at} { set at $b2 }
    }
  }
  lassign $best far p ry orient; $inst setOrient $orient; $inst setLocation $p $ry; $inst setPlacementStatus PLACED; lappend taken($ry) [list $p [expr {$p + $w}]]
  return [list $p $ry]
}
proc xy {t} { lassign [$t getAvgXY] ok x y; return [list [expr {round($x)}] [expr {round($y)}]] }
if {[llength $rows]<2} {error "no clock buffer rows"}
set initial [llength [$block getInsts]]
set new {}
foreach index {0 3} n [list $n0 $n3] {
  set tap [$block findInst cp_t_lane$index]
  if {$tap eq "NULL"} {error "missing tap"}
  set drv [$tap findITerm Y]
  set stem [$drv getNet]
  set loads {}
  foreach pin [$stem getITerms] {if {[$pin isInputSignal]} {lappend loads $pin}}
  if {[llength $loads]!=1 || [llength [$stem getBTerms]]} {error "unexpected clock tap fanout"}
  set load [lindex $loads 0]
  set pname [format "%s/%s" [[$load getInst] getName] [[$load getMTerm] getName]]
  if {![string match cp_* $pname]} {error "unexpected clock endpoint $pname"}
  set sigtype [$stem getSigType]
  puts "END_TAP $index $pname $sigtype"
  for {set step 1} {$step<=$n} {incr step} {
    lassign [xy $load] x y
    lassign [xy $drv] dx dy
    set loads [get_pins $pname]
    if {[llength $loads]!=1} {error "missing tap input"}
    set id [format "extra_clk_%s_%s" $index $step]
    set changed [sta::sta_to_db_inst [insert_buffer -buffer_cell $master -load_pins $loads -buffer_name $id -net_name branch_$id]]
    set location [place_near $changed $x $y $dx $dy]
    lappend new $changed
    set in [[$changed findITerm A] getNet]
    set out [[$changed findITerm Y] getNet]
    if {$in ne $stem || [$drv getNet] ne $stem || [$load getNet] ne $out || $out eq $stem || [llength [$out getITerms]]!=2 || [llength [$in getITerms]]!=2} {error "bad branch"}
    $out setSigType $sigtype
    puts "FLASH_DELAY $id [$changed getName] $master $location [$changed getOrient] [$in getName] [$out getName]"
    set drv [$changed findITerm Y]
    set stem $out
  }
}
if {[llength [$block getInsts]]!=$initial+$n0+$n3} {error "instance count changed"}
global_connect
foreach cell $new {
 set bb [$cell getBBox]
 set bounds [list [$bb xMin] [$bb yMin] [$bb xMax] [$bb yMax]]
 lassign $bounds x1 y1 x2 y2
 set legal 0
 foreach row $rows {
  lassign $row y l r orient site
  if {$y==$y1 && $x1>=$l && $x2<=$r && ($x1-$l)%$site==0 && [$cell getOrient] eq $orient} {set legal 1;break}
 }
 if {!$legal} {error "bad cell site"}
 foreach other [$block getInsts] {
  if {$other eq $cell} {continue}
  set box [$other getBBox]
  if {[$box xMax]>$x1 && [$box xMin]<$x2 && [$box yMax]>$y1 && [$box yMin]<$y2} {error "overlap with [$other getName]"}
 }
}
puts "FLASH_SITES_OK [llength $new] $initial"
eval [string range $text $pos end]
puts "END_ELECTRICAL"
report_check_types -max_slew -max_capacitance -max_fanout -violators -digits 4
puts "END_DELAY $n0 $n3"
