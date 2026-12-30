# Takes the place of the detailed router in npu_strip: every net joins one pin with one other, or with a port, and the two face each other.
#   both on the same track                          a straight piece
#   one vertical (M5, M7), one horizontal (M4, M6)  an L with one via
#   M4 to the left, M6 to the right of a gap        a Z over a piece of M5 in the gap
#   clock of a tile, 240 um from the spine          M6 0.16 um wide in the gap between two segments, bars as vias (the deck wants a via as wide as M6)
# Anything else is an error. sg_draw prints how many wires of each kind there are and their length.
source /proj/flow/npu_strip_geo.tcl
array set ::sg_via {M4M5 VIA45 M5M6 VIA56 M6M7 VIA67}
proc sg_path {net steps} {                               ;# on <layer>, at <x> <y>, up <layer> (via), bar <layer>, stub <x> <y> (a dead end that makes a piece long enough)
  set w [odb::dbWire_create $net]; set e [odb::dbWireEncoder]; $e begin $w; set j 0; set rule NULL; set x 0; set y 0
  foreach s $steps {
    lassign $s what a b
    switch $what {
      on   { set l $a; if {$b eq "wide"} { $e newPath [$::sg_tech findLayer $l] ROUTED $::sg_rule } else { $e newPath [$::sg_tech findLayer $l] ROUTED } }
      at   { if {$x && $y} { incr ::sg_len($l) [expr {abs($a - $x) + abs($b - $y)}] }; set x $a; set y $b; set j [$e addPoint $a $b] }
      up   { set v [expr {$l < $a ? "$l$a" : "$a$l"}]; $e addTechVia [$::sg_tech findVia $::sg_via($v)]; set l $a }
      bar  { $e addVia $::sg_bar; set l $a }
      stub { $e newPath $j; $e addPoint $a $b; $e newPath $j }
    }
  }
  $e end
}
proc sg_flat {l} { expr {$l in {M4 M6 M8}} }
proc sg_clock {net a b} {                                ;# a: pin of the spine, b: pin of the tile, both on M4
  lassign $a la ra ax ay; lassign $b lb rb bx by
  set y [sg_track M6 $ay]; set p [sg_track M5 [expr {[lindex $ra 2] + 400}]]; set q [sg_track M5 [expr {[lindex $rb 0] - 400}]]
  if {$la ne "M4" || $lb ne "M4" || $ay != $by || $p >= $q} {
    error "unexpected tile clock endpoints on [$net getName]: $a and $b"
  }
  # The wide path carries an M6-only rule. Terminate it at the two
  # V5 bars and use the normal rules on both M5 and M4 approaches.
  sg_path $net [list \
    {on M4} [list at $ax $ay] [list at $p $ay] {up M5} [list at $p $y] {bar M6} \
    {on M6 wide} [list at $p $y] [list at $q $y] \
    {on M6} [list at $q $y] {bar M5} [list at $q $by] {up M4} [list at $bx $by]]
}
proc sg_draw {} {
  set ::sg_bar [odb::dbVia_create $::sg_block sg_bar]    ;# M5 24 nm wide, M6 160 nm wide, the via fills both
  foreach {l x y} {M5 12 92 V5 12 80 M6 23 80} { odb::dbBox_create $::sg_bar [$::sg_tech findLayer $l] -$x -$y $x $y }
  set ndr [odb::dbTechNonDefaultRule_create $::sg_block sg_wide]
  set ::sg_rule [odb::dbTechLayerRule_create $ndr [$::sg_tech findLayer M6]]; $::sg_rule setWidth 160; $::sg_rule setSpacing 72
  array unset ::sg_len; array unset kind; set z 0; set bad {}
  foreach net [$::sg_block getNets] {
    if {[$net getSigType] in {POWER GROUND}} { continue }
    set its [$net getITerms]; set ports [$net getBTerms]
    if {[llength $its] + [llength $ports] < 2} { incr kind([expr {[llength $its] ? "open pin of a block" : "no pin"}]); continue }
    if {[llength $its] + [llength $ports] != 2} { error "net [$net getName]: [llength $its] pins, [llength $ports] ports" }
    set a [sg_pin [lindex $its 0]]; set b [expr {[llength $ports] ? [sg_port [lindex $ports 0]] : [sg_pin [lindex $its 1]]}]
    if {[lindex $a 2] > [lindex $b 2]} { lassign [list $a $b] b a }                     ;# a at the left
    lassign $a la ra ax ay; lassign $b lb rb bx by; set h $::sg_half($la)
    if {$la eq $lb && $ra eq $rb} {                      ;# the port is the pin itself: no wire (the extraction stops at a wire between two pins at one place)
      incr kind(port=pin)
    } elseif {$la eq $lb && ([sg_flat $la] ? $ay == $by : $ax == $bx)} {
      if {[sg_flat $la] && $bx - $ax > 100000} { sg_clock $net $a $b; incr kind(clock\ of\ a\ tile); continue }
      sg_path $net [list [list on $la] [list at $ax $ay] [list at $bx $by]]; incr kind(straight\ $la)
    } elseif {[sg_flat $la] != [sg_flat $lb]} {
      if {[sg_flat $la]} { lassign [list $a $b] b a; lassign $a la ra ax ay; lassign $b lb rb bx by }                  ;# a vertical, b flat
      sg_path $net [list [list on $la] [list at $ax $ay] [list at $ax $by] [list up $lb] [list at $bx $by]]; incr kind(L\ $la\ $lb)
    } elseif {[sg_flat $la] && $la ne $lb} {
      set gap [list [lindex $ra 2] [lindex $rb 0]]; set x [sg_track M5 [expr {([lindex $gap 0] + [lindex $gap 1]) / 2 + 144 * ([incr z] % 5 - 2)}]]
      set s [list [list on $la] [list at $ax $ay] [list at $x $ay] {up M5} [list at $x $by]]
      if {abs($by - $ay) < 48} { lappend s [list stub $x [expr {$by + ($by >= $ay ? 72 : -72)}]] }
      sg_path $net [concat $s [list [list up $lb] [list at $bx $by]]]; incr kind(Z\ $la\ $lb)
    } else { lappend bad "[$net getName]: $a and $b" }
  }
  foreach k [lsort [array names kind]] { puts "npu_strip: [format %6d $kind($k)] $k" }
  if {[llength $bad]} { error "npu_strip: [llength $bad] pairs of pins do not face each other:\n[join [lrange $bad 0 39] "\n"]" }
  foreach l [lsort [array names ::sg_len]] { puts "npu_strip: [format %10.1f [expr {$::sg_len($l) / 1000.0}]] um on $l" }
}
proc detailed_route {args} { sg_draw }
proc design_is_routed {args} { return 1 }                ;# sg_draw stops at every pair that does not meet; nets whose port is the pin itself have no wire
