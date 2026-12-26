# Wire drawer for attn_tile: copies npu_strip_wires.tcl and adds M6 interval-colored Z-jogs for the 79 M5 pins per attn_group
# whose top and bottom edges differ by 48 nm (1 M5 track) in the extracted attn_group_asap7_1000_cg.tar.xz database.
source /proj/flow/npu_strip_geo.tcl
array set ::sg_via {M4M5 VIA45 M5M6 VIA56 M6M7 VIA67}
proc sg_path {net steps} {                               ;# on <layer>, at <x> <y>, up <layer> (via), bar <layer>, stub <x> <y>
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
  if {$ay != $by} { error "clock of a tile: $ay and $by" }
  sg_path $net [list {on M4} [list at $ax $ay] [list at $p $ay] {up M5} [list at $p $y] [list on M6 wide] [list at $p $y] [list at $q $y]]
}
proc sg_draw {} {
  set ::sg_bar [odb::dbVia_create $::sg_block sg_bar]    ;# M5 24 nm wide, M6 160 nm wide, the via fills both
  foreach {l x y} {M5 12 92 V5 12 80 M6 23 80} { odb::dbBox_create $::sg_bar [$::sg_tech findLayer $l] -$x -$y $x $y }
  set ndr [odb::dbTechNonDefaultRule_create $::sg_block sg_wide]
  set ::sg_rule [odb::dbTechLayerRule_create $ndr [$::sg_tech findLayer M6]]; $::sg_rule setWidth 160; $::sg_rule setSpacing 72
  array unset ::sg_len; array unset kind; array unset m5_jogs; set z 0; set bad {}
  foreach net [$::sg_block getNets] {
    if {[$net getSigType] in {POWER GROUND}} { continue }
    set its [$net getITerms]; set ports [$net getBTerms]
    if {[llength $its] + [llength $ports] < 2} { incr kind([expr {[llength $its] ? "open pin of a block" : "no pin"}]); continue }
    if {[llength $its] + [llength $ports] != 2} { error "net [$net getName]: [llength $its] pins, [llength $ports] ports" }
    set a [sg_pin [lindex $its 0]]; set b [expr {[llength $ports] ? [sg_port [lindex $ports 0]] : [sg_pin [lindex $its 1]]}]
    if {[lindex $a 2] > [lindex $b 2]} { lassign [list $a $b] b a }                     ;# a at the left
    lassign $a la ra ax ay; lassign $b lb rb bx by; set h $::sg_half($la)
    if {$la eq $lb && $ra eq $rb} {                      ;# the port is the pin itself: no wire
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
    } elseif {$la eq "M5" && $lb eq "M5" && $ax != $bx} {
      if {$ay > $by} { lassign [list $a $b] b a; lassign $a la ra ax ay; lassign $b lb rb bx by } ;# lower-y pin first
      set gap_bot [lindex $ra 3]; set gap_top [lindex $rb 1]
      set lo [expr {$ax < $bx ? $ax : $bx}]; set hi [expr {$ax > $bx ? $ax : $bx}]
      lappend m5_jogs($gap_bot) [list $lo $hi $net $ax $ay $bx $by $gap_top]
    } else { lappend bad "[$net getName]: $a and $b" }
  }
  set max_tracks 0
  foreach gap_bot [lsort -integer [array names m5_jogs]] {
    set track_end {}
    foreach j [lsort -integer -index 0 $m5_jogs($gap_bot)] {
      lassign $j lo hi net ax ay bx by gap_top
      set placed -1
      for {set t 0} {$t < [llength $track_end]} {incr t} {
        if {[lindex $track_end $t] + 128 < $lo} {
          set placed $t
          lset track_end $t $hi
          break
        }
      }
      if {$placed < 0} {
        set placed [llength $track_end]
        lappend track_end $hi
      }
      set yt [sg_track M6 [expr {$gap_bot + 384 + $placed * 128}]]
      if {$yt >= [expr {$gap_top - 300}]} {
        error "attn_tile: M5 jog track $placed at y=$yt exceeds gap bound $gap_top (gap_bot=$gap_bot)"
      }
      set stub_x [expr {$bx + ($bx >= $ax ? 32 : -32)}]
      sg_path $net [list {on M5} [list at $ax $ay] [list at $ax $yt] {up M6} [list at $bx $yt] [list stub $stub_x $yt] {up M5} [list at $bx $by]]
      incr kind(jog\ M5-M6-M5)
    }
    if {[llength $track_end] > $max_tracks} { set max_tracks [llength $track_end] }
  }
  foreach k [lsort [array names kind]] { puts "attn_tile: [format %6d $kind($k)] $k" }
  if {$max_tracks > 0} { puts "attn_tile: up to $max_tracks M6 jog tracks used per gap" }
  if {[llength $bad]} { error "attn_tile: [llength $bad] pairs of pins do not face each other:\n[join [lrange $bad 0 39] "\n"]" }
  foreach l [lsort [array names ::sg_len]] { puts "attn_tile: [format %10.1f [expr {$::sg_len($l) / 1000.0}]] um on $l" }
}
proc detailed_route {args} { sg_draw }
proc design_is_routed {args} { return 1 }
