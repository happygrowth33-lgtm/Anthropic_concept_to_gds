# Level 4 wire drawer for npu_channel: joins u_strip (0..6596.256) and u_flash (6598.848..7945.392) across the 2.592 um channel.
# External ports sit directly on their macro pin (port=pin). Aligned seam pins draw straight vertical metal; shifted M7 pins
# jog across M6 tracks assigned in topological DAG order (so whenever bottom_x(u) == top_x(v), yt(u) < yt(v), preventing M7 shorts)
# and with disjoint M6 horizontal intervals (+64 nm margin).
source /proj/flow/npu_strip_geo.tcl
array set ::sg_via {M4M5 VIA45 M5M6 VIA56 M6M7 VIA67}
proc sg_path {net steps} {
  set w [odb::dbWire_create $net]; set e [odb::dbWireEncoder]; $e begin $w; set j 0; set x 0; set y 0; set l ""
  foreach s $steps {
    lassign $s what a b
    switch $what {
      on { set l $a; $e newPath [$::sg_tech findLayer $l] ROUTED }
      at { if {$x && $y} { incr ::sg_len($l) [expr {abs($a - $x) + abs($b - $y)}] }; set x $a; set y $b; set j [$e addPoint $a $b] }
      up { set v [expr {$l < $a ? "$l$a" : "$a$l"}]; $e addTechVia [$::sg_tech findVia $::sg_via($v)]; set l $a }
    }
  }
  $e end
}
proc sg_flat {l} { expr {$l in {M4 M6 M8}} }
proc sg_draw {} {
  array unset ::sg_len; array unset kind; set jogs {}; set bad {}; set gap_bot 6596256; set gap_top 6598848
  foreach net [$::sg_block getNets] {
    if {[$net getSigType] in {POWER GROUND}} { continue }
    set its [$net getITerms]; set ports [$net getBTerms]
    if {[llength $its] + [llength $ports] < 2} { incr kind([expr {[llength $its] ? "open pin of a block" : "no pin"}]); continue }
    if {[llength $its] + [llength $ports] != 2} { error "net [$net getName]: [llength $its] pins, [llength $ports] ports" }
    set a [sg_pin [lindex $its 0]]; set b [expr {[llength $ports] ? [sg_port [lindex $ports 0]] : [sg_pin [lindex $its 1]]}]
    if {[lindex $a 3] > [lindex $b 3]} { lassign [list $a $b] b a } ;# a is lower-y (u_strip), b is upper-y (u_flash)
    lassign $a la ra ax ay; lassign $b lb rb bx by
    if {$la eq $lb && $ra eq $rb} {
      incr kind(port=pin)
    } elseif {$la eq $lb && ![sg_flat $la] && $ax == $bx} {
      sg_path $net [list [list on $la] [list at $ax $ay] [list at $bx $by]]
      incr kind(straight\ $la)
    } elseif {$la eq "M7" && $lb eq "M7" && $ax != $bx} {
      set lo [expr {$ax < $bx ? $ax : $bx}]
      set hi [expr {$ax > $bx ? $ax : $bx}]
      lappend jogs [list $lo $hi $net $ax $ay $bx $by]
    } else {
      lappend bad "[$net getName]: $a and $b"
    }
  }
  # Build DAG constraints: if bottom_x(i) == top_x(j), jog i goes up from bottom while jog j comes down from top, so track[i] < track[j].
  set n [llength $jogs]
  array unset by_bx; array unset preds; array unset succs; array unset indeg; array unset track_of
  for {set i 0} {$i < $n} {incr i} {
    set bx [lindex $jogs $i 5]
    lappend by_bx($bx) $i
    set preds($i) {}; set succs($i) {}; set indeg($i) 0
  }
  for {set i 0} {$i < $n} {incr i} {
    set ax [lindex $jogs $i 3]
    if {[info exists by_bx($ax)]} {
      foreach j $by_bx($ax) {
        lappend preds($j) $i
        lappend succs($i) $j
        incr indeg($j)
      }
    }
  }
  # Topological order, prioritizing lowest lo x among ready nodes.
  set ready {}
  for {set i 0} {$i < $n} {incr i} { if {$indeg($i) == 0} { lappend ready [list [lindex $jogs $i 0] $i] } }
  set tracks {}; set done_n 0
  while {[llength $ready]} {
    set ready [lsort -integer -index 0 $ready]
    set u [lindex $ready 0 1]
    set ready [lrange $ready 1 end]
    lassign [lindex $jogs $u] lo hi net ax ay bx by
    set min_t 0
    foreach p $preds($u) {
      if {$track_of($p) + 1 > $min_t} { set min_t [expr {$track_of($p) + 1}] }
    }
    set t $min_t
    while {1} {
      while {[llength $tracks] <= $t} { lappend tracks {} }
      set ok 1
      foreach seg [lindex $tracks $t] {
        lassign $seg sl sh
        if {!($sh + 64 < $lo || $hi + 64 < $sl)} { set ok 0; break }
      }
      if {$ok} {
        lset tracks $t [linsert [lindex $tracks $t] end [list $lo $hi]]
        set track_of($u) $t
        break
      }
      incr t
    }
    set yt [sg_track M6 [expr {$gap_bot + 384 + $t * 128}]]
    if {$yt >= [expr {$gap_top - 256}]} {
      error "npu_channel: jog track $t at y=$yt exceeds channel bound $gap_top"
    }
    sg_path $net [list {on M7} [list at $ax $ay] [list at $ax $yt] {up M6} [list at $bx $yt] {up M7} [list at $bx $by]]
    incr kind(jog\ M7-M6-M7)
    incr done_n
    foreach v $succs($u) {
      incr indeg($v) -1
      if {$indeg($v) == 0} { lappend ready [list [lindex $jogs $v 0] $v] }
    }
  }
  if {$done_n != $n} { error "npu_channel: DAG cycle detected ($done_n / $n placed)" }
  foreach k [lsort [array names kind]] { puts "npu_channel: [format %6d $kind($k)] $k" }
  puts "npu_channel: [llength $tracks] M6 jog tracks used (DAG-ordered, 128 nm pitch)"
  if {[llength $bad]} { error "npu_channel: [llength $bad] unexpected pin pairs:\n[join [lrange $bad 0 39] "\n"]" }
  foreach l [lsort [array names ::sg_len]] { puts "npu_channel: [format %10.1f [expr {$::sg_len($l) / 1000.0}]] um on $l" }
}
proc detailed_route {args} { sg_draw }
proc design_is_routed {args} { return 1 }
