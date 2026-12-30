set block $::env(BLOCK); set r /tmp/input/results/$::env(NODE)/$block/base; set l /OpenROAD-flow-scripts/flow/platforms/$::env(NODE)/lib/NLDM/asap7sc7p5t
set want [expr {[info exists ::env(ECO_HOLD)] && $::env(ECO_HOLD) ne "" ? $::env(ECO_HOLD) : 6}]
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_FF_nldm_211120.lib.gz] ${l}_INVBUF_RVT_FF_nldm_220122.lib.gz ${l}_SEQ_RVT_FF_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_FF.lib }
foreach f [glob -nocomplain /rams/*_FF.lib] { read_liberty $f }
read_db /work/lane_guide.odb
set ::env(DESIGN_NAME) $block; if {![info exists ::env(IO_LATENCY)]} { set ::env(IO_LATENCY) 0 }
source /proj/flow/constraint.sdc; foreach c [all_clocks] { if {[llength [get_property $c sources]]} { set_propagated_clock $c } }; set_input_transition 40 [all_inputs]

set r /work/results/asap7/npu_rd_lane/base
set clk_min M2;set dbu 1000
set db_block [ord::get_db_block]
check_placement -placeable -verbose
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
set reopened {}
set cells 0
foreach spec $sizes {
  lassign $spec id old new
  set inst [$db_block findInst $id]
  if {$inst eq "NULL" || [[$inst getMaster] getName] ne $new} {error "lost change $id"}
  foreach pt [$inst getITerms] {
    set net [$pt getNet]
    if {$net ne "NULL" && [$net getSigType] eq "SIGNAL"} {dict set reopened [$net getName] $net}
  }
}
foreach inst [$db_block getInsts] {
  if {![regexp {^lane_(hold|slew)_[0-9]+$} [$inst getName]]} {continue}
  incr cells
  foreach m {A Y} {
    set net [[$inst findITerm $m] getNet]
    if {$net eq "NULL" || [$net getSigType] ne "SIGNAL"} {error "unconnected ECO buffer"}
    dict set reopened [$net getName] $net
  }
}
if {[dict size $reopened]!=86 || $cells!=23} {error "unexpected net/cell counts"}
dict for {nm net} $reopened {
  if {[$net getWire] ne "NULL" || ![llength [$net getGuides]]} {error "changed $nm not guided"}
}
puts "REOPENED [dict size $reopened] NETS, $cells BUFFERS, [llength $sizes] SIZED"

set_routing_layers -signal $::env(MIN_ROUTING_LAYER)-$::env(MAX_ROUTING_LAYER) -clock $clk_min-$::env(MAX_ROUTING_LAYER)
detailed_route -output_drc /work/eco_drc.rpt -output_maze /work/eco_maze.log -verbose 1 -drc_report_iter_step 5
set n [detailed_route_num_drvs]; puts "ECO router's violations $n"
write_db $r/5_2_route.odb; write_sdc -no_timestamp $r/5_2_route.sdc
set long 0; set lost 0                                                 ;# some versions hand out the length of a wire as a pointer that Tcl cannot read: all.sh then takes the router's own sum
foreach net [$db_block getNets] { set wire [$net getWire]; if {$wire ne "NULL"} { if {[catch { incr long [$wire getLength] }]} { set lost 1; break } } }
set f [open /work/logs/$::env(NODE)/$block/base/5_2_route.json w]          ;# what the sign-off reads of the router's own log
puts $f "{\"detailedroute__route__drc_errors\": $n, \"detailedroute__route__wirelength\": [expr {$lost ? -1 : $long / $dbu}]}"; close $f
