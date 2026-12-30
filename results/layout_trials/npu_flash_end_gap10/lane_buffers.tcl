# Insert a single noninverting driver in each of the two direct r_valid paths.
# Run in a fresh copy of the identical CTS design and retain the original constraints.
set fh [open /tmp/code/lane_sta.tcl r]
set text [read $fh]
close $fh
set pos [string first {set_propagated_clock [get_clocks clk]} $text]
if {$pos < 0} {error "missing sta stage"}
eval [string range $text 0 [expr {$pos-1}]]
if {$variant ne "r2"} {error "use the R2 read lane views"}
set master $::env(VALID_DRIVER)
if {$master ni {BUFx24_ASAP7_75t_R BUFx16f_ASAP7_75t_R BUFx12f_ASAP7_75t_R BUFx8_ASAP7_75t_R}} {error "unexpected driver"}
if {[[ord::get_db] findMaster $master] eq "NULL"} {error "master not found"}
set db_block $block
array set taken {}
foreach i [$db_block getInsts] { if {[[$i getMaster] isCoreAutoPlaceable] || [[$i getMaster] getType] eq "CORE_WELLTAP"} { set b [$i getBBox]; lappend taken([$b yMin]) [list [$b xMin] [$b xMax]] } }
set rows {}; foreach row [$db_block getRows] { set b [$row getBBox]; if {[$b yMin]<1099278 || [$b yMax]>1108722} {continue}; lappend rows [list [$b yMin] [$b xMin] [$b xMax] [$row getOrient] [[$row getSite] getWidth]] }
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
if {[llength $rows]<2} {error "no rows in the lane gap"}
set initial [llength [$block getInsts]]
set loads {}
foreach p [get_pins *u_lane/r_valid] {
 set plain [string map {\\ {}} [get_full_name $p]]
 if {[regexp {lane\[(\d)\].u_lane/r_valid$} $plain -> index]} {dict set loads $index $p}
}
if {[dict size $loads]!=4} {error "wrong count of lane valid pins"}
foreach index {0 3} {
 set name [lindex [lsort $lanes] $index]
 set sink [[$block findInst $name] findITerm r_valid]
 set n [$sink getNet]
 set drv [$n getFirstOutput]
 if {[llength [$n getITerms]]!=2 || [[$drv getInst] getName] ne "u_link"} {error "expected direct path"}
 lassign [xy $sink] x y
 lassign [xy $drv] dx dy
 set loc_y [expr {($y+$dy)/2}]
 set changed [sta::sta_to_db_inst [insert_buffer -buffer_cell $master -load_pins [list [dict get $loads $index]] -buffer_name flash_valid_buf_$index -net_name flash_valid_branch_$index]]
 set location [place_near $changed $x $loc_y $dx $dy]
 set in [[$changed findITerm A] getNet]
 set out [[$changed findITerm Y] getNet]
 if {$in ne $n || [$drv getNet] ne $n || [$sink getNet] ne $out || $out eq $n || [llength [$out getITerms]]!=2 || [llength [$in getITerms]]!=2} {error "wrong connection"}
 puts "FLASH_BUFFER $index $master $location [$changed getOrient] [$in getName] [$out getName]"
}
if {[llength [$block getInsts]]!=$initial+2} {error "instance count changed"}
global_connect
eval [string range $text $pos end]
puts "END_ELECTRICAL"
report_check_types -max_slew -max_capacitance -max_fanout -violators -digits 4
puts "END_DRIVER $master"
