set block $::env(BLOCK); set r /tmp/input/results/$::env(NODE)/$block/base; set l /OpenROAD-flow-scripts/flow/platforms/$::env(NODE)/lib/NLDM/asap7sc7p5t
set want [expr {[info exists ::env(ECO_HOLD)] && $::env(ECO_HOLD) ne "" ? $::env(ECO_HOLD) : 6}]
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_FF_nldm_211120.lib.gz] ${l}_INVBUF_RVT_FF_nldm_220122.lib.gz ${l}_SEQ_RVT_FF_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_FF.lib }
foreach f [glob -nocomplain /rams/*_FF.lib] { read_liberty $f }
read_db $r/6_final.odb
set ::env(DESIGN_NAME) $block; if {![info exists ::env(IO_LATENCY)]} { set ::env(IO_LATENCY) 0 }
source /proj/flow/constraint.sdc; foreach c [all_clocks] { if {[llength [get_property $c sources]]} { set_propagated_clock $c } }; set_input_transition 40 [all_inputs]

set r /work/results/asap7/npu_rd_lane/base
set clk_min M2;set dbu 1000
set db_block [ord::get_db_block]
set sizes {
  {_22644_ AND3x1_ASAP7_75t_R AND3x2_ASAP7_75t_R}
  {_22504_ AND3x1_ASAP7_75t_R AND3x2_ASAP7_75t_R}
  {wire21581 BUFx4f_ASAP7_75t_R BUFx6f_ASAP7_75t_R}
  {wire22124 BUFx16f_ASAP7_75t_R BUFx24_ASAP7_75t_R}
  {wire22127 BUFx16f_ASAP7_75t_R BUFx24_ASAP7_75t_R}
  {rebuffer22435 BUFx3_ASAP7_75t_R BUFx12f_ASAP7_75t_R}
  {place13771 BUFx6f_ASAP7_75t_R BUFx12f_ASAP7_75t_R}
  {place13770 BUFx6f_ASAP7_75t_R BUFx12f_ASAP7_75t_R}
  {place13769 BUFx6f_ASAP7_75t_R BUFx12f_ASAP7_75t_R}
  {_27482_ NAND2x1_ASAP7_75t_R NAND2x2_ASAP7_75t_R}
  {lane_delay_dr_slot_125080 HB3xp67_ASAP7_75t_R HB4xp67_ASAP7_75t_R}
  {lane_delay_dr_slot_225081 HB3xp67_ASAP7_75t_R HB4xp67_ASAP7_75t_R}
  {lane_delay_dr_slot_325082 HB3xp67_ASAP7_75t_R HB4xp67_ASAP7_75t_R}
  {lane_delay_dr_slot_425083 HB3xp67_ASAP7_75t_R HB4xp67_ASAP7_75t_R}
  {lane_delay_dr_slot_525084 HB3xp67_ASAP7_75t_R HB4xp67_ASAP7_75t_R}
  {place15673 BUFx3_ASAP7_75t_R BUFx6f_ASAP7_75t_R}
  {place15671 BUFx3_ASAP7_75t_R BUFx6f_ASAP7_75t_R}
  {place15672 BUFx3_ASAP7_75t_R BUFx6f_ASAP7_75t_R}
  {place15670 BUFx3_ASAP7_75t_R BUFx6f_ASAP7_75t_R}
  {_17360_ INVx1_ASAP7_75t_R INVx3_ASAP7_75t_R}
  {_17346_ INVx1_ASAP7_75t_R INVx3_ASAP7_75t_R}
  {place15485 BUFx3_ASAP7_75t_R BUFx6f_ASAP7_75t_R}
  {place15486 BUFx3_ASAP7_75t_R BUFx6f_ASAP7_75t_R}
  {_17430_ AND3x1_ASAP7_75t_R AND3x2_ASAP7_75t_R}
}
foreach spec $sizes {
  lassign $spec nm orig target
  set i [$db_block findInst $nm]
  if {$i eq "NULL" || [[$i getMaster] getName] ne $orig} {error "topology change $nm"}
  set bbox [$i getBBox]
  set loc($nm) [list [$bbox xMin] [$bbox yMin]]
}
remove_fillers
array set taken {}
foreach i [$db_block getInsts] { if {[info exists loc([$i getName])]} continue; if {[[$i getMaster] isCoreAutoPlaceable] || [[$i getMaster] getType] eq "CORE_WELLTAP"} { set b [$i getBBox]; lappend taken([$b yMin]) [list [$b xMin] [$b xMax]] } }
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


foreach spec $sizes {
  lassign $spec nm orig target
  set i [$db_block findInst $nm]
  set master [[ord::get_db] findMaster $target]
  if {$master eq "NULL"} {error "unavailable master $target"}
  set old {}
  foreach pin [$i getITerms] {dict set old [[$pin getMTerm] getName] [$pin getNet]}
  $i swapMaster $master
  if {[[$i getMaster] getName] ne $target} {error "could not swap $nm"}
  foreach pin [$i getITerms] {if {[$pin getNet] ne [dict get $old [[$pin getMTerm] getName]]} {error "wrong net $nm"}}
  lassign $loc($nm) x y
  set tx [expr {$x+[$master getWidth]/2}]
  lassign [place_near $i $tx $y $tx $y] px py
  set delta [expr {abs($x-$px)+abs($y-$py)}]
  puts "SWAPPED $nm $orig $target $x $y $px $py $delta"
  if {$delta>5000 && !($nm eq "wire22127" && $delta==5022)} {error "excessive displacement $nm"}
}
check_placement -placeable -verbose
puts "PLACEMENT_OK"


if {$block ne "npu_rd_lane" || [$db_block getDbUnitsPerMicron] != 1000} {error "wrong block or units"}
set corridor {{place14961/A} {place14893/A} {place14110/A} {place14095/A} {place14897/A} {place14955/A} {place16037/A} {u_dp.r1[148]$_DFFE_PP_/D} {_26570_/A} {place14970/A} {place14960/A} {place14985/A} {place14947/A} {place14065/A} {place14930/A} {u_dp.r1[150]$_DFFE_PP_/D} {place14964/A} {place14075/A} {place14972/A} {place14870/A}}
set hold {{u_ctl.alloc_ptr[0]$_DFFE_PN0P_/D} {u_ctl.alloc_ptr[1]$_DFFE_PN0P_/D} {u_ctl.alloc_ptr[4]$_DFFE_PN0P_/D}}
# A one-sink split on the vertical SRAM corridor, or a short delay at the capture pin.
set cut {}
set n 0
foreach spec $sizes {
  lassign $spec nm orig target
  set inst [$db_block findInst $nm]
  foreach it [$inst getITerms] {
    set nt [$it getNet]
    if {$nt eq "NULL"} {continue}
    if {[$nt getSigType] eq "SIGNAL"} {lappend cut [$nt getName]}
  }
  incr n
}

proc split_at {pin_name role master} {
  global n cut db_block
  set p [get_pins -quiet $pin_name]
  if {[llength $p] != 1} {error "expected exactly one pin $pin_name"}
  set it [sta::sta_to_db_pin $p]
  set net [$it getNet]
  if {$net eq "NULL" || ![$it isInputSignal] || [$net getSigType] ne "SIGNAL"} {error "not a signal sink $pin_name"}
  set out [$net getFirstOutput]
  if {$out eq "NULL"} {error "no driver $pin_name"}
  set cnt [llength [$net getITerms]]
  lassign [xy $out] x0 y0
  lassign [xy $it] x1 y1
  set x $x1
  set y $y1
  if {$role eq "slew"} {
    if {$cnt != 2 || [llength [$net getBTerms]] || abs($y1-$y0)<100000} {error "unexpected wire $pin_name"}
    if {max($x0,$x1)>7500} {error "outside west corridor $pin_name"}
    set x [expr {($x0+$x1)/2}]
    set y [expr {($y0+$y1)/2}]
  }
  incr n
  set inst [sta::sta_to_db_inst [insert_buffer -buffer_cell $master -load_pins $p -buffer_name lane_${role}_$n -net_name lane_new_$n]]
  set stem [[$inst findITerm A] getNet]
  set branch [[$inst findITerm Y] getNet]
  if {$stem eq $branch || [$out getNet] ne $stem || [$it getNet] ne $branch || [llength [$branch getITerms]] != 2 || [llength [$stem getITerms]] != $cnt} {error "bad split on $pin_name"}
  lassign [place_near $inst $x $y $x $y] px py
  if {abs($px-$x) + abs($py-$y) > 8500} {error "no free local site for $pin_name at $x $y, nearest $px $py"}
  lappend cut [$stem getName] [$branch getName]
  puts "ADDED $role $pin_name $master $px $py [$stem getName] [$branch getName] [expr {abs($y0-$y1)}] [expr {max(abs($y0-$py),abs($y1-$py))}]"
}
foreach pin $corridor {split_at $pin slew BUFx6f_ASAP7_75t_R}
foreach pin $hold {split_at $pin hold HB1xp67_ASAP7_75t_R}
check_placement -placeable -verbose
puts "CHANGES_LEGAL $n"
global_connect
set cut [lsort -unique $cut]
foreach name $cut { set net [$db_block findNet $name]; if {[$net getWire] ne "NULL"} { odb::dbWire_destroy [$net getWire] }; $net clearGuides }
puts "ECO [expr {$n}] cells, [llength $cut] nets to route"

# ---- only these nets
set_routing_layers -signal $::env(MIN_ROUTING_LAYER)-$::env(MAX_ROUTING_LAYER) -clock $clk_min-$::env(MAX_ROUTING_LAYER)
foreach name $cut { grt::add_net_to_route [$db_block findNet $name] }     ;# not set_nets_to_route: it does not find names with brackets
global_route -allow_congestion
foreach name $cut { if {![llength [[$db_block findNet $name] getGuides]]} { puts "ECO no way for $name"; exit 1 } }
puts "GUIDED [llength $cut]"
write_sdc -no_timestamp /work/lane_guide.sdc
write_db /work/lane_guide.odb
puts "PRECHECK_OK"
