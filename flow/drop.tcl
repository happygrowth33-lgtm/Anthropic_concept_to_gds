# Voltage drop of a finished block on both supplies: TT, 1.0 GHz (CHECK_PS), new random data on every bus in every cycle. Every hard macro counts
# with the power of its own sign-off, a memory with the energy of its model. Called by all.sh (lay.py check); result: /work/drop.json
#   The current comes in where the level above connects: at every crossing of our highest power stripes with the straps of the next metal,
#   M6 over M5 (level 1) and M7 over M6 every 68 tracks = 4.35 um, M8 over M7 (level 2, straps of the strip) every 54 tracks = 4.32 um, M9 over M8 (level 3) as
#   DROP_TRACKS says. What those straps, the bumps and the package lose comes on top, and inside a hard macro its own drop.
set plat /OpenROAD-flow-scripts/flow/platforms/asap7; set b $::env(BLOCK); set r /work/results/asap7/$b/base/6_final; set l $plat/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz] ${l}_INVBUF_RVT_TT_nldm_220122.lib.gz ${l}_SEQ_RVT_TT_nldm_220123.lib] { read_liberty $f }
if {[info exists ::env(MACROS)]} { foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_TT.lib } }
source /proj/flow/busy.tcl
foreach f [glob -nocomplain /rams/*_TT.lib] { read_ram $f }
read_db $r.odb
set ::env(DESIGN_NAME) $b; set ::env(IO_LATENCY) 0; set ::env(CLK_PS) [expr {[info exists ::env(CHECK_PS)] && $::env(CHECK_PS) ne "" ? $::env(CHECK_PS) : 1000}]
set mine [list b $b r $r plat $plat]; source /proj/flow/constraint.sdc; foreach {n v} $mine { set $n $v }; foreach c [all_clocks] { if {[llength [get_property $c sources]]} { set_propagated_clock $c } }; wires $r; source $plat/setRC.tcl
busy; memories on; set own [power_mw]; set in 0; set lines {}; set missing {}
foreach {i m} [hard_macros] {
  set w [macro_mw $m TT busy]; if {$w eq ""} { lappend missing $m; continue }
  set_pdnsim_inst_power -inst $i -power [expr {1e-3 * $w}]; set in [expr {$in + $w}]
}
set block [ord::get_db_block]; set top 0
# Filler cells draw no current, but each one is a point of the supply grid for the tool: hbf_die_pins has 623,551 beside 43,000 other cells. With them it was stopped at 8 GB;
#   without them it still comes close to 8, so give it 10. The result hardly moves: hbf_boot 3.36 and 3.65 mV without them, 3.44 and 3.65 with them.
foreach i [$block getInsts] { if {[[$i getMaster] isFiller]} { odb::dbInst_destroy $i } }
foreach i [$block getInsts] { if {[[$i getMaster] isBlock]} { set kind([string map {\\ {}} [$i getName]]) [[$i getMaster] getName] } }
foreach w [[$block findNet VDD] getSWires] { foreach x [$w getWires] { if {![$x isVia]} { set top [expr {max($top, [[$x getTechLayer] getRoutingLevel])}] } } }
set tracks [expr {[info exists ::env(DROP_TRACKS)] && $::env(DROP_TRACKS) ne "" ? $::env(DROP_TRACKS) : [dict get {5 68 6 68 7 54 8 54} $top]}]
set_pdnsim_net_voltage -net VDD -voltage 0.70; set_pdnsim_net_voltage -net VSS -voltage 0.0; set_pdnsim_source_settings -strap_track_pitch $tracks
puts "DROP power own $own macros $in top_metal M$top tracks $tracks"
# drop_rails.py starts a fresh OpenROAD for each rail of a large grid.
set rails {VDD VSS}
set report /work/drop.json
if {[info exists ::env(DROP_RAIL)]} {
  set rail $::env(DROP_RAIL)
  if {$rail ni $rails} { error "unknown supply rail $rail" }
  set rails [list $rail]
  set report /work/drop_$rail.json
}
foreach n $rails {
  puts "NET $n"; with_output_to_variable t "analyze_power_grid -net $n -source_type STRAPS -voltage_file /work/drop_$n.csv"; puts $t      ;# in quotes: braces would hide \$n
  foreach {k p} {used {Total power\s*:\s*(\S+)} average {Average IR drop\s*:\s*(\S+)} worst {Worstcase IR drop\s*:\s*(\S+)}} { if {![regexp $p $t -> $k]} { puts "no \"$k\" in the report of $n"; exit 1 } }
  # At the pins of the macros: the drop inside them comes on top
  array unset at; set f [open /work/drop_$n.csv]; gets $f
  while {[gets $f line] >= 0} { set c [split $line ,]; set i [string map {\\ {}} [lindex $c 0]]
    if {[info exists kind($i)]} { set v [expr {1e3 * abs([lindex $c end] - ($n eq "VDD" ? 0.70 : 0.0))}]; if {![info exists at($kind($i))] || $v > $at($kind($i))} { set at($kind($i)) $v } } }
  close $f
  if {[llength $rails] == 2} { file delete /work/drop_$n.csv }
  lappend lines "\"$n\": {\"worst_mv\": [format %.2f [expr {1e3 * $worst}]], \"average_mv\": [format %.3f [expr {1e3 * $average}]], \"analysed_mw\": [format %.2f [expr {1e3 * $used}]], \"worst_at_macros_mv\": {[join [lmap m [lsort [array names at]] {format {"%s": %.2f} $m $at($m)}] {, }]}}"
}
set f [open $report w]
puts $f "{\"corner\": \"TT 0.70 V\", \"clock_ps\": $::env(CLK_PS), \"power_mw\": [format %.2f [expr {$own + $in}]], \"of_it_hard_macros_mw\": [format %.2f $in], \"macros_without_power\": \[[join [lmap m [lsort -unique $missing] {string cat \" $m \"}] ,]\], \"top_metal\": \"M$top\", \"straps_above_every_tracks\": $tracks, [join $lines {, }]}"
close $f; exit
