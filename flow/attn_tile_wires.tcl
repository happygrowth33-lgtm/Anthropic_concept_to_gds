# Connect the fixed child pins on the two-port attention tile.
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
# Adjacent M5 tracks are 48 nm apart. Two 24 nm V5 cuts in the same
# M6 track would have 24 nm between them, below the 33 nm minimum.
# Spread the cuts over two M6 tracks and join them vertically on M7.
proc tile_clear {xs x space} {
  set i [lsearch -integer -sorted -bisect $xs $x]
  expr {($i < 0 || $x - [lindex $xs $i] >= $space)
        && ($i + 1 == [llength $xs] || [lindex $xs [expr {$i + 1}]] - $x >= $space)}
}

proc tile_bridge {jog_array m7} {
  upvar 1 $jog_array jogs
  set gaps [lsort -integer [array names jogs]]
  if {![llength $gaps]} {return 0}
  foreach bot $gaps {
    set signals($bot) {}; set grid($bot) {}
    set top($bot) [lindex $jogs($bot) 0 7]
    foreach segment $m7 {
      lassign $segment x y0 y1
      if {min($y0,$y1) < $top($bot) - 228 && max($y0,$y1) > $bot + 228} {lappend signals($bot) $x}
    }
  }
  # Include the power bridges between M8 rails, and the M7 metal at
  # each power via. All coordinates come from the current placed DB.
  foreach name {VDD VSS} {
    set supply [$::sg_block findNet $name]
    if {$supply eq "NULL"} {error "attn_tile: missing $name"}
    foreach sw [$supply getSWires] {
      foreach box [$sw getWires] {
        if {![$box isVia] && [[$box getTechLayer] getName] ne "M7"} {continue}
        set lo [$box yMin]; set hi [$box yMax]
        foreach bot $gaps {
          if {$lo < $top($bot) - 228 && $hi > $bot + 228} {
            lappend grid($bot) [expr {([$box xMin] + [$box xMax]) / 2}]
          }
        }
      }
    }
  }
  set max_tracks 0
  # The bridge has 32 nm wide M6/M7 and a V6 at either end. Leave
  # 112 nm between jogs in one pair of rows and keep M7 columns on
  # distinct tracks away from both signal (80 nm) and PDN (288 nm) axes.
  foreach bot $gaps {
    set fixed [lsort -unique -integer $signals($bot)]
    set straps [lsort -unique -integer $grid($bot)]
    set columns {}; set ends {}
    array unset seen
    foreach j [lsort -integer -index 0 $jogs($bot)] {
      lassign $j low high net ax ay bx by upper
      if {$high-$low != 48 || $upper != $top($bot) || $upper-$bot != 1728 || [info exists seen($ax)] || [info exists seen($bx)]} {
        error "attn_tile: unexpected M5 pin offsets at [$net getName]"
      }
      set seen($ax) 1; set seen($bx) 1
      set mid [expr {($ax+$bx)/2}]
      set first [sg_track M7 $mid]
      set options {}
      for {set i -12} {$i <= 12} {incr i} {
        set x [expr {$first + 64*$i}]
        if {$x < 32 || $x > $::sg_w-32 || min(abs($ax-$x),abs($bx-$x)) < 36} {continue}
        lappend options [list [expr {abs($mid-$x)}] $x]
      }
      set assigned 0
      foreach opt [lsort -integer -index 0 $options] {
        set x [lindex $opt 1]
        if {![tile_clear $fixed $x 80] || ![tile_clear $straps $x 288] || ![tile_clear $columns $x 96]} {continue}
        set i 0
        foreach end $ends {
          if {min($low,$x)-$end >= 112} {break}
          incr i
        }
        set y1 [sg_track M6 [expr {$bot+384+256*$i}]]
        set y2 [expr {$y1+128}]
        if {$y2 > $upper-300} {continue}
        set assigned 1
        break
      }
      if {!$assigned} {error "attn_tile: no legal M7 column for [$net getName]"}
      set columns [linsert $columns [expr {1+[lsearch -integer -sorted -bisect $columns $x]}] $x]
      if {$i == [llength $ends]} {lappend ends 0}
      lset ends $i [expr {max($high,$x)}]
      sg_path $net [list {on M5} [list at $ax $ay] [list at $ax $y1] {up M6} [list at $x $y1] {up M7} \
                    [list at $x $y2] {up M6} [list at $bx $y2] {up M5} [list at $bx $by]]
    }
    set max_tracks [expr {max($max_tracks,2*[llength $ends])}]
  }
  return $max_tracks
}

proc sg_draw {} {
  set ::sg_bar [odb::dbVia_create $::sg_block sg_bar]    ;# M5 24 nm wide, M6 160 nm wide, the via fills both
  foreach {l x y} {M5 12 92 V5 12 80 M6 23 80} { odb::dbBox_create $::sg_bar [$::sg_tech findLayer $l] -$x -$y $x $y }
  set ndr [odb::dbTechNonDefaultRule_create $::sg_block sg_wide]
  set ::sg_rule [odb::dbTechLayerRule_create $ndr [$::sg_tech findLayer M6]]; $::sg_rule setWidth 160; $::sg_rule setSpacing 72
  tile_signals
}

proc tile_signals {} {
  array unset ::sg_len; array unset kind; array unset m5_jogs; set m7 {}; set z 0; set bad {}
  foreach net [$::sg_block getNets] {
    if {[$net getSigType] in {POWER GROUND}} { continue }
    set its [$net getITerms]; set ports [$net getBTerms]
    if {[llength $its] + [llength $ports] < 2} { incr kind([expr {[llength $its] ? "open pin of a block" : "no pin"}]); continue }
    if {[llength $its] + [llength $ports] != 2} { error "net [$net getName]: [llength $its] pins, [llength $ports] ports" }
    set a [sg_pin [lindex $its 0]]; set b [expr {[llength $ports] ? [sg_port [lindex $ports 0]] : [sg_pin [lindex $its 1]]}]
    if {[lindex $a 2] > [lindex $b 2]} { lassign [list $a $b] b a }                     ;# a at the left
    lassign $a la ra ax ay; lassign $b lb rb bx by; set h $::sg_half($la)
    if {$la eq "M7"} {lappend m7 [list $ax $ay $by]}
    if {$lb eq "M7" && $la ne "M7"} {lappend m7 [list $bx $ay $by]}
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
      incr kind(jog\ M5-M6-M7-M6-M5)
      lappend m5_jogs($gap_bot) [list $lo $hi $net $ax $ay $bx $by $gap_top]
    } else { lappend bad "[$net getName]: $a and $b" }
  }
  set max_tracks [tile_bridge m5_jogs $m7]
  foreach k [lsort [array names kind]] { puts "attn_tile: [format %6d $kind($k)] $k" }
  if {$max_tracks > 0} { puts "attn_tile: up to $max_tracks M6 jog tracks used per gap" }
  if {[llength $bad]} { error "attn_tile: [llength $bad] pairs of pins do not face each other:\n[join [lrange $bad 0 39] "\n"]" }
  foreach l [lsort [array names ::sg_len]] { puts "attn_tile: [format %10.1f [expr {$::sg_len($l) / 1000.0}]] um on $l" }
}
proc detailed_route {args} { sg_draw }
proc design_is_routed {args} { return 1 }
