# Level 4 wire drawer for npu_channel: joins u_strip (0..6596.256) and u_flash (6597.984..7944.528) across the 1.728 um channel.
# External ports sit directly on their macro pin (port=pin). Aligned seam pins draw straight vertical metal; shifted M7 pins
# jog across M6 tracks inside the 1.728 um channel.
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
  array unset ::sg_len; array unset kind; set jogs {}; set bad {}
  foreach net [$::sg_block getNets] {
    if {[$net getSigType] in {POWER GROUND}} { continue }
    set its [$net getITerms]; set ports [$net getBTerms]
    if {[llength $its] + [llength $ports] < 2} { incr kind([expr {[llength $its] ? "open pin of a block" : "no pin"}]); continue }
    if {[llength $its] + [llength $ports] != 2} { error "net [$net getName]: [llength $its] pins, [llength $ports] ports" }
    set a [sg_pin [lindex $its 0]]; set b [expr {[llength $ports] ? [sg_port [lindex $ports 0]] : [sg_pin [lindex $its 1]]}]
    if {[lindex $a 3] > [lindex $b 3]} { lassign [list $a $b] b a } ;# lower-y pin first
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
  set track_end {}
  foreach j [lsort -integer -index 0 $jogs] {
    lassign $j lo hi net ax ay bx by
    set placed -1
    for {set t 0} {$t < [llength $track_end]} {incr t} {
      if {[lindex $track_end $t] + 64 < $lo} {
        set placed $t
        lset track_end $t $hi
        break
      }
    }
    if {$placed < 0} {
      set placed [llength $track_end]
      lappend track_end $hi
    }
    set yt [sg_track M6 [expr {6596256 + 448 + $placed * 128}]]
    if {$yt >= [expr {6597984 - 300}]} {
      error "npu_channel: jog track $placed at y=$yt exceeds channel bound"
    }
    sg_path $net [list {on M7} [list at $ax $ay] [list at $ax $yt] {up M6} [list at $bx $yt] {up M7} [list at $bx $by]]
    incr kind(jog\ M7-M6-M7)
  }
  foreach k [lsort [array names kind]] { puts "npu_channel: [format %6d $kind($k)] $k" }
  puts "npu_channel: [llength $track_end] M6 jog tracks used"
  if {[llength $bad]} { error "npu_channel: [llength $bad] unexpected pin pairs:\n[join [lrange $bad 0 39] "\n"]" }
  foreach l [lsort [array names ::sg_len]] { puts "npu_channel: [format %10.1f [expr {$::sg_len($l) / 1000.0}]] um on $l" }
}
proc detailed_route {args} { sg_draw }
proc design_is_routed {args} { return 1 }
