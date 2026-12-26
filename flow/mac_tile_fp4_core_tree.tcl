# Clock of the tile (PRE_CTS_TCL). The clock enters on the left at half height. A trunk of repeaters, laid out here by hand, goes over the
# same number of buffers and the same length of wire to all four groups; the registers above the first group and those beside every
# group get trees of the tool, each with a root of its own at the trunk. The registers of the rows tick GROUP_PS after the
# clock pin of their group (tree of the group and of the row, typical corner): the roots of the other trees wait as long as it takes.
set ::hop 93.04
proc tile_buf {name master x y in {out ""}} {
  set block [ord::get_db_block]; set u [$block getDbUnitsPerMicron]; set y0 [[$block getCoreArea] yMin]
  set i [odb::dbInst_create $block $master $name]
  $i setLocation [expr {int(round($x / 0.054)) * 54 * $u / 1000}] [expr {int(round(($y * $u - $y0) / 270.0)) * 270 + $y0}]
  $i setPlacementStatus PLACED
  [$i findITerm A] connect $in
  if {$out eq ""} { set out [odb::dbNet_create $block ${name}_n]; $out setSigType CLOCK }
  [$i findITerm Y] connect $out; incr ::tile_count; return $out
}
proc tile_way {name master x from to in} {              ;# repeaters from height `from` (not itself) to height `to` (with it), at most `hop` apart
  set n [expr {int(ceil(abs($to - $from) / $::hop - 0.05))}]
  for {set k 1} {$k <= $n} {incr k} { set in [tile_buf ${name}_$k $master $x [expr {$from + ($to - $from) * $k / $n}] $in] }
  return $in
}
proc tile_tree {} {
  set block [ord::get_db_block]; set db [ord::get_db]; set u [expr {double([$block getDbUnitsPerMicron])}]; set ::tile_count 0
  set big [$db findMaster BUFx24_ASAP7_75t_R]; set clk [$block findNet clk]
  set b [[lindex [$clk getBTerms] 0] getBBox]; set yc [expr {([$b yMin] + [$b yMax]) / 2 / $u}]
  set regs {}
  foreach it [$clk getITerms] {
    set i [$it getInst]; set b [$it getBBox]; set y [expr {([$b yMin] + [$b yMax]) / 2 / $u}]
    if {[$i isBlock]} { regexp {grp8\D*(\d+)} [$i getName] -> g; set pin($g) $it; set yg($g) $y } else { lappend regs [list $it $y] }
  }
  set top [expr {$yg(0) + 743.04 / 2}]                   ;# upper edge of the first group
  foreach r $regs {
    lassign $r it y; set n [expr {$y > $top ? "top" : "g[expr {min(3, max(0, int(($top - $y) / 744.384)))}]"}]; lappend sinks($n) $it
  }
  set root [tile_buf ck_root $big 1.6 $yc $clk]
  set x 3.0
  foreach {half a b} {up 0 1 down 2 3} {
    set yn [expr {($yg($a) + $yg($b)) / 2}]; set node [tile_way ck_$half $big $x $yc $yn $root]
    foreach g [list $a $b] {
      set end($g) [tile_way ck_g$g $big $x $yn $yg($g) $node]
      $pin($g) disconnect; $pin($g) connect $end($g)
    }
  }
  set end(top) [tile_way ck_top $big $x $yg(0) [expr {$top + 14}] $end(0)]
  foreach n [array names sinks] {
    set y [expr {$n eq "top" ? $top + 14 : $yg([string index $n 1])}]
    set net [odb::dbNet_create $block clk_$n]; $net setSigType CLOCK
    tile_buf clkroot_$n $big 5.0 $y $end([expr {$n eq "top" ? "top" : [string index $n 1]}]) $net
    foreach it $sinks($n) { $it disconnect; $it connect $net }
    puts "tile_tree: [llength $sinks($n)] registers on clk_$n"; lappend ::tile_nets clk_$n
  }
  puts "tile_tree: $::tile_count buffers by hand"
}
proc tile_at {pins} {                                    ;# mean arrival, ps
  set sum 0; foreach p $pins { set sum [expr {$sum + [get_property $p arrival_max_rise]}] }
  return [expr {$sum / [llength $pins]}]
}
proc tile_pad {} {                                       ;# buffers behind the roots, until their registers tick with those of the rows
  set block [ord::get_db_block]; set u [expr {double([$block getDbUnitsPerMicron])}]; set small [[ord::get_db] findMaster BUFx12f_ASAP7_75t_R]
  estimate_parasitics -placement; set_propagated_clock [all_clocks]
  set pins {}; foreach i [$block getInsts] { if {[$i isBlock]} { lappend pins [get_pins "[$i getName]/clk"] } }
  set grp [tile_at $pins]
  set goal [expr {$grp + $::env(GROUP_PS)}]
  foreach name $::tile_nets {
    set root [$block findInst clkroot_[string range $name 4 end]]
    set pins {}; set todo [list [$block findNet $name]]; array unset seen
    while {[llength $todo]} {
      set todo [lassign $todo n]
      foreach it [$n getITerms] {
        if {[$it isOutputSignal]} continue
        set i [$it getInst]; set out [$i findITerm Y]
        if {[string match "*BUF*" [[$i getMaster] getName]]} { if {[$out getNet] ne "NULL"} { lappend todo [$out getNet] } } elseif {![string match "*INV*" [[$i getMaster] getName]]} { lappend pins [get_pins [$i getName]/[[$it getMTerm] getName]] }
      }
    }
    set at [tile_at $pins]; set n [expr {max(0, int(round(($goal - $at) / $::env(PAD_PS))))}]
    puts "tile_pad $name: [llength $pins] registers tick at [format %.0f $at] ps, those of the rows at [format %.0f $goal]: $n buffers"
    set b [$root getBBox]; set x [expr {[$b xMin] / $u}]; set y [expr {[$b yMin] / $u}]
    set it [$root findITerm A]; set net [$it getNet]; $it disconnect
    for {set k 0} {$k < $n} {incr k} { set net [tile_buf ck_pad_[string range $name 4 end]_$k $small [expr {$x + 1.6 * ($k % 2) - 1.6}] [expr {$y - 1.08 - 0.27 * $k}] $net] }
    $it connect $net
  }
  global_connect
}
set ::tile_nets {}
tile_tree
global_connect
rename clock_tree_synthesis tool_clock_tree_synthesis
proc clock_tree_synthesis {args} {
  tool_clock_tree_synthesis {*}[lsearch -all -inline -not $args -repair_clock_nets] -clk_nets $::tile_nets
  tile_pad
}
if {[llength [info commands repair_timing_helper]] && ![llength [info commands tile_orig_repair_timing_helper]]} {
  rename repair_timing_helper tile_orig_repair_timing_helper
  proc repair_timing_helper {args} { tile_orig_repair_timing_helper -max_passes 2 -max_iterations 150 {*}$args }
}
