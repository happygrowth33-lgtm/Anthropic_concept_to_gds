set block $::env(BLOCK); set r /tmp/input/results/$::env(NODE)/$block/base; set l /OpenROAD-flow-scripts/flow/platforms/$::env(NODE)/lib/NLDM/asap7sc7p5t
set want [expr {[info exists ::env(ECO_HOLD)] && $::env(ECO_HOLD) ne "" ? $::env(ECO_HOLD) : 6}]
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_FF_nldm_211120.lib.gz] ${l}_INVBUF_RVT_FF_nldm_220122.lib.gz ${l}_SEQ_RVT_FF_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_FF.lib }
foreach f [glob -nocomplain /rams/*_FF.lib] { read_liberty $f }
read_db $r/6_final.odb
set ::env(DESIGN_NAME) $block; if {![info exists ::env(IO_LATENCY)]} { set ::env(IO_LATENCY) 0 }
source /proj/flow/constraint.sdc; foreach c [all_clocks] { if {[llength [get_property $c sources]]} { set_propagated_clock $c } }; set_input_transition 40 [all_inputs]


set r /work/results/asap7/weight_stage_ctl/base
set db_block [ord::get_db_block];set dbu [$db_block getDbUnitsPerMicron];set cut {};set clk_min M2;set n 0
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

source /tmp/trial/weight_plan.tcl
if {$block ne "weight_stage_ctl" || $dbu != 1000} {error "Wrong baseline"}
foreach fix $fixes {
  lassign $fix netName drv master count x y cell sinks
  set wire [$db_block findNet $netName]
  set output [$wire getFirstOutput]
  if {[[$output getInst] getName] ne $drv || [[[$output getInst] getMaster] getName] ne $master || [llength [$wire getITerms]]!=$count+1} { error "Wrong topology for $netName" }
  set loads {}
  foreach nm $sinks {
    set it [$db_block findITerm $nm]
    if {$it eq "NULL" || [[$it getNet] getName] ne $netName || ![$it isInputSignal]} {error "Wrong load $nm"}
    lappend loads [get_pins $nm]
  }
  incr n
  set inst [sta::sta_to_db_inst [insert_buffer -buffer_cell $cell -load_pins $loads -buffer_name eco_slew_$n -net_name eco_branch_$n]]
  lassign [xy $output] dx dy
  set loc [place_near $inst $x $y $dx $dy]
  puts "SLEW ECO $netName $cell [llength $sinks] loads at $loc"
  set stem [[$inst findITerm A] getNet]
  set branch [[$inst findITerm Y] getNet]
  if {$branch eq "NULL" || $stem eq "NULL" || $stem eq $branch || [llength [$branch getITerms]] != 1+[llength $sinks]} {error "bad connection on $netName"}
  foreach nm $sinks {
    if {[[[$db_block findITerm $nm] getNet] getName] ne [$branch getName]} {error "wrong branch $nm"}
  }
  puts "SPLIT [$stem getName] -> [$branch getName]"
  lappend cut [$stem getName] [$branch getName]
}
# Keep net326's M4 via patch clear of the power stripe at (22.956,67.230).
set tie [$db_block findNet net326]
if {$tie eq "NULL" || [[[$tie getFirstOutput] getInst] getName] ne "_150343__327"} {error "unexpected net326"}
lappend cut net326
odb::dbObstruction_create $db_block [[ord::get_db_tech] findLayer M4] 22876 67255 22888 67265
check_placement -placeable -verbose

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
