# The power grid of all blocks, clean in the kit's own deck. The kit's recipe breaks V4.M5.AUX.2 and V2.M3.AUX.2 at every via (stripes of
# 120 nm over vias of 24 nm) and V6.S.1-2-3. Found and repaired by `die` (lay/die/pdn_trial): stripes of M5 as narrow as a signal wire and
# on a track, so that every via is as wide as its metal, and vias between M6 and M7 80 nm apart. pdn_post.tcl does the rest after pdngen.
# One file for all kinds of blocks. What a block may set in its .mk (um, from the edge of the core):
#   PDN_TOP              layer of the power pins: M5 (hard macro, M6 of the block above crosses it) or M7 (core, M8 of the strip crosses it)
#   M5_PITCH, M5_OFFSET  2.688 = 56 tracks (a multiple of 0.048), first track 0.25 or more inside. Every piece of a row of cells between
#                        macros needs a pair of these stripes: closer or shifted where the places of the macros ask for it
#   M6_PITCH, M7_PITCH   4.32, and M6_OFFSET, M7_OFFSET 1.504
# Macros hang on the layer above their power pins: memories (M4) on the M5 stripes that run over them, hard macros of ours (M5) on M6.
proc pdn_get {name default} { expr {[info exists ::env($name)] && $::env($name) ne "" ? $::env($name) : $default} }
set pdn_top [pdn_get PDN_TOP M5]
set x0 [ord::dbu_to_microns [[[ord::get_db_block] getCoreArea] xMin]]
set pdn_first [expr {$x0 + [pdn_get M5_OFFSET [format %.3f [expr {0.012 + 0.048 * ceil(($x0 + 0.238) / 0.048 - 1e-6) - $x0}]]]}]
set pdn_off [expr {($pdn_first - 0.012) / 0.048}]
if {abs($pdn_off - round($pdn_off)) > 1e-3} { error "pdn.tcl: M5_OFFSET puts the stripes beside the tracks (0.012 + 0.048 i): first stripe at $pdn_first" }

set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}
define_pdn_grid -name {top} -voltage_domains {CORE} -pins $pdn_top
add_pdn_stripe -grid {top} -layer {M1} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M2} -width {0.018} -pitch {0.54} -offset {0} -followpins
# no ring: the stripes end with the core, so a pin at the edge may stand anywhere
add_pdn_stripe -grid {top} -layer {M5} -width {0.024} -spacing {0.072} -pitch [pdn_get M5_PITCH 2.688] -offset [format %.3f [expr {$pdn_first - $x0}]]
add_pdn_connect -grid {top} -layers {M1 M2}
add_pdn_connect -grid {top} -layers {M2 M5}
if {$pdn_top eq "M7"} {
  add_pdn_stripe -grid {top} -layer {M6} -width {0.288} -spacing {0.096} -pitch [pdn_get M6_PITCH 4.32] -offset [pdn_get M6_OFFSET 1.504]
  add_pdn_stripe -grid {top} -layer {M7} -width {0.288} -spacing {0.096} -pitch [pdn_get M7_PITCH 4.32] -offset [pdn_get M7_OFFSET 1.504]
  add_pdn_connect -grid {top} -layers {M5 M6}
  add_pdn_connect -grid {top} -layers {M6 M7} -cut_pitch 0.080
}

array unset pdn_macros; array unset pdn_seen
foreach inst [[ord::get_db_block] getInsts] {
  set m [$inst getMaster]; set n [$m getName]
  if {![$m isBlock] || [info exists pdn_seen($n)]} { continue }
  set pdn_seen($n) 1; set high ""
  foreach t [$m getMTerms] {
    if {[$t getSigType] ne "POWER"} { continue }
    foreach p [$t getMPins] { foreach b [$p getGeometry] { set l [$b getTechLayer]; if {$l ne "NULL" && [$l getName] > $high} { set high [$l getName] } } }
  }
  lappend pdn_macros($high) $n
}
foreach {pins above halo} {M4 M5 0.5 M5 M6 0.2} {
  if {![info exists pdn_macros($pins)]} { continue }
  define_pdn_grid -name "macros_$pins" -voltage_domains {CORE} -macro -cells $pdn_macros($pins) -orient {R0 R180 MX MY} -halo [list $halo $halo $halo $halo]
  add_pdn_connect -grid "macros_$pins" -layers [list $pins $above]
  puts "power grid: $pdn_macros($pins) on $above"
  unset pdn_macros($pins)
}
if {[array size pdn_macros]} { error "pdn.tcl: no rule for macros with power pins on [array get pdn_macros]" }
