# Local repairs on a finished layout. By default, add delay cells for hold at the fast corner. ECO_LINK_CLOCK instead repairs three clock nets in d19.
# The cut nets get new guides. The detailed router can also adjust nearby wires. Called by all.sh (step "eco") with NODE, BLOCK, CLK_PS,
# MACROS and ECO_HOLD (slack in ps wanted at FF, default 6); reads 6_final.*, writes 5_2_route.*, from where the flow goes on. lec.py proves afterwards
# that the function is the same, connect.py that every wire is there, the sign-off that the times are right.
set block $::env(BLOCK); set r /work/results/$::env(NODE)/$block/base; set l /OpenROAD-flow-scripts/flow/platforms/$::env(NODE)/lib/NLDM/asap7sc7p5t
set want [expr {[info exists ::env(ECO_HOLD)] && $::env(ECO_HOLD) ne "" ? $::env(ECO_HOLD) : 6}]
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_FF_nldm_211120.lib.gz] ${l}_INVBUF_RVT_FF_nldm_220122.lib.gz ${l}_SEQ_RVT_FF_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_FF.lib }
foreach f [glob -nocomplain /rams/*_FF.lib] { read_liberty $f }
read_db $r/6_final.odb
set ::env(DESIGN_NAME) $block; if {![info exists ::env(IO_LATENCY)]} { set ::env(IO_LATENCY) 0 }
source /proj/flow/constraint.sdc; foreach c [all_clocks] { if {[llength [get_property $c sources]]} { set_propagated_clock $c } }; set_input_transition 40 [all_inputs]; read_spef $r/6_final.spef

proc worst {delay pin} { set w 1e9; foreach p [find_timing_paths -path_delay $delay -to $pin] { set w [expr {min($w, [get_property $p slack])}] }; return $w }
proc early {} {                                                        ;# pins that miss the wanted hold: {slack name}
  global want; set out {}
  foreach p [find_timing_paths -path_delay min -slack_max $want -group_path_count 20000 -unique_paths_to_endpoint -from [get_clocks clk] -to [get_clocks clk]] {
    lappend out [list [get_property $p slack] [get_full_name [get_property $p endpoint]]]
  }
  return $out
}

# ---- free places in the rows: everything but fill cells is taken
set db_block [ord::get_db_block]; set dbu [$db_block getDbUnitsPerMicron]
set cut {}
set clk_min $::env(MIN_ROUTING_LAYER)
if {[info exists ::env(ECO_LINK_CLOCK)] && $::env(ECO_LINK_CLOCK) eq "1"} {
  source /proj/flow/eco/hbf_link_dev_clock.tcl
  set cut [repair_link_clock $db_block]
  set clk_min M6
  set todo {}
} else {
  set todo [early]; puts "ECO [llength $todo] pins below $want ps at FF"
}
if {![llength $todo] && ![llength $cut]} { file copy -force $r/6_final.odb $r/5_2_route.odb; file copy -force $r/6_final.sdc $r/5_2_route.sdc; exit }
remove_fillers
array set taken {}
foreach i [$db_block getInsts] { if {[[$i getMaster] isCoreAutoPlaceable] || [[$i getMaster] getType] eq "CORE_WELLTAP"} { set b [$i getBBox]; lappend taken([$b yMin]) [list [$b xMin] [$b xMax]] } }
set rows {}; foreach row [$db_block getRows] { set b [$row getBBox]; lappend rows [list [$b yMin] [$b xMin] [$b xMax] [$row getOrient] [[$row getSite] getWidth]] }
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
proc driver {net} {                                                    ;# where a net starts: at a cell or at a port
  foreach t [$net getITerms] { if {[$t isOutputSignal]} { return [xy $t] } }
  foreach t [$net getBTerms] { set b [$t getBBox]; return [list [expr {([$b xMin] + [$b xMax]) / 2}] [expr {([$b yMin] + [$b yMax]) / 2}]] }
}

# ---- one delay cell per pin, the smallest that is enough at FF; two behind each other if the largest is not
set cells {HB1xp67_ASAP7_75t_R HB2xp67_ASAP7_75t_R HB3xp67_ASAP7_75t_R HB4xp67_ASAP7_75t_R}; set n 0
foreach e $todo {
  lassign $e slack name; set pin [get_pins $name]; set it [sta::sta_to_db_pin $pin]; if {[worst min $pin] >= $want} { continue }
  set net [$it getNet]; set old $net; set room [worst max $pin]
  foreach o [list $net [$it getInst]] { if {[$o isDoNotTouch]} { $o setDoNotTouch 0 } }        ;# the pairs of a synchronizer are locked; a delay cell between them does no harm
  for {set k 0} {$k < 3} {incr k} {
    incr n; set inst [sta::sta_to_db_inst [insert_buffer -buffer_cell HB1xp67_ASAP7_75t_R -load_pins $pin -buffer_name eco_hold_$n -net_name eco_net_$n]]
    foreach c $cells { $inst swapMaster [[ord::get_db] findMaster $c]; if {[worst min $pin] >= $want} { break } }
    lassign [xy $it] x y; lassign [driver $old] dx dy; lassign [place_near $inst $x $y $dx $dy] px py
    lappend cut [$old getName] [[$it getNet] getName]; puts [format "ECO %s %.1f ps, now %.1f; %s at %.2f %.2f, %.1f um from the pin; set-up %.1f, now %.1f" $name $slack [worst min $pin] [[$inst getMaster] getName] [expr {1.0 * $px / $dbu}] [expr {1.0 * $py / $dbu}] [expr {(abs($px - $x) + abs($py - $y)) / 1.0 / $dbu}] $room [worst max $pin]]
    if {[worst min $pin] >= $want} { break }
  }
}
global_connect
set cut [lsort -unique $cut]
foreach name $cut { set net [$db_block findNet $name]; if {[$net getWire] ne "NULL"} { odb::dbWire_destroy [$net getWire] }; $net clearGuides }
puts "ECO [expr {$n}] cells, [llength $cut] nets to route"

# ---- only these nets
set_routing_layers -signal $::env(MIN_ROUTING_LAYER)-$::env(MAX_ROUTING_LAYER) -clock $clk_min-$::env(MAX_ROUTING_LAYER)
foreach name $cut { grt::add_net_to_route [$db_block findNet $name] }     ;# not set_nets_to_route: it does not find names with brackets
global_route -allow_congestion
foreach name $cut { if {![llength [[$db_block findNet $name] getGuides]]} { puts "ECO no way for $name"; exit 1 } }
detailed_route -output_drc /work/eco_drc.rpt -output_maze /work/eco_maze.log -verbose 1 -drc_report_iter_step 5
set n [detailed_route_num_drvs]; puts "ECO router's violations $n"
write_db $r/5_2_route.odb; write_sdc -no_timestamp $r/5_2_route.sdc
set long 0; set lost 0                                                 ;# some versions hand out the length of a wire as a pointer that Tcl cannot read: all.sh then takes the router's own sum
foreach net [$db_block getNets] { set wire [$net getWire]; if {$wire ne "NULL"} { if {[catch { incr long [$wire getLength] }]} { set lost 1; break } } }
set f [open /work/logs/$::env(NODE)/$block/base/5_2_route.json w]          ;# what the sign-off reads of the router's own log
puts $f "{\"detailedroute__route__drc_errors\": $n, \"detailedroute__route__wirelength\": [expr {$lost ? -1 : $long / $dbu}]}"; close $f
