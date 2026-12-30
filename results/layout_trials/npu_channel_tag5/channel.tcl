# NPU channel signal trial and optional M8 to M9 power grid using the updated strip and the gap10 flash placement.
set platform /OpenROAD-flow-scripts/flow/platforms/asap7/lef
read_lef -tech $platform/asap7_tech_1x_201209.lef
read_lef -library $platform/asap7sc7p5t_28_R_1x_220121a.lef
foreach m {npu_strip npu_flash_end} {read_lef -library /tmp/channel/$m.lef}
read_verilog /work/results/asap7/npu_channel/base/1_2_yosys.v
link_design npu_channel
set with_power [info exists ::env(CHANNEL_PDN)]
if {$with_power} {
  add_global_connection -net VDD -inst_pattern {.*} -pin_pattern {^VDD$} -power
  add_global_connection -net VSS -inst_pattern {.*} -pin_pattern {^VSS$} -ground
  global_connect
}
set fd [open /proj/flow/npu_channel_place.txt]
lassign [gets $fd] _ name x _ y
close $fd
if {$name ne "npu_channel"} {error "unexpected channel dimensions"}
initialize_floorplan -die_area [list 0 0 $x $y] -core_area [list 0 0 $x $y] -site asap7sc7p5t
proc find_macros {} {
  set macros {}
  foreach inst [[ord::get_db_block] getInsts] {
    if {![[$inst getMaster] isBlock]} {error "unexpected cell [$inst getName]"}
    lappend macros $inst
  }
  return $macros
}
if {![llength [info commands place_macro]]} {proc place_macro {args} {error "no macro placer"}}
source /proj/flow/npu_strip_macros.tcl
source /proj/flow/npu_strip_rows.tcl
if {$with_power} {
  source /OpenROAD-flow-scripts/flow/platforms/asap7/openRoad/make_tracks.tcl
  set ::env(MACROS) {npu_strip npu_flash_end}
  source /proj/flow/npu_channel_pdn.tcl
  global_connect
  pdngen -failed_via_report /tmp/channel/failed_vias.rpt
}
source /proj/flow/npu_channel_pins.tcl
if {[llength [find_macros]] != 2} {error "require two child macros"}
check_placement -placeable -verbose
set lower [[$::sg_block findInst u_strip] getBBox]
set upper [[$::sg_block findInst u_flash] getBBox]
set bot [$lower yMax]
set top [$upper yMin]
puts "CHANNEL_GAP_NM $bot $top [expr {$top-$bot}]"
if {$bot!=6596160 || $top!=6598848} {error "unexpected child bounds"}
set internal 0
set external 0
set open 0
set f [open /tmp/channel/pairs.tsv w]
puts $f "net\tfrom\tto\tlow_layer\tlow_x\tlow_y\thigh_layer\thigh_x\thigh_y"
foreach net [$::sg_block getNets] {
  if {[$net getSigType] in {POWER GROUND}} {continue}
  set terms [$net getITerms]
  set ports [$net getBTerms]
  if {[llength $ports] == 1 && [llength $terms] == 1} {
    if {[sg_pin [lindex $terms 0]] ne [sg_port [lindex $ports 0]]} {error "detached port [$net getName]"}
    incr external
  } elseif {[llength $terms]==1 && ![llength $ports]} {
    if {[[[lindex $terms 0] getMTerm] getIoType] ne "OUTPUT"} {error "undriven pin"}
    incr open
  } elseif {![llength $ports] && [llength $terms]==2} {
    lassign $terms a b
    if {[[$a getInst] getName] ne "u_strip"} {lassign [list $a $b] b a}
    if {[[$a getInst] getName] ne "u_strip" || [[$b getInst] getName] ne "u_flash"} {error "not a seam pair"}
    if {[[$a getMTerm] getIoType] eq [[$b getMTerm] getIoType]} {error "wrong pin directions"}
    lassign [sg_pin $a] la ra ax ay
    lassign [sg_pin $b] lb rb bx by
    if {$ay>$bot || $by<$top} {error "pins outside child boxes"}
    puts $f [join [list [$net getName] [[$a getMTerm] getName] [[$b getMTerm] getName] $la $ax $ay $lb $bx $by] "\t"]
    incr internal
  } else {
    error "unexpected fanout [$net getName]"
  }
}
close $f
puts "CHANNEL_COUNTS internal $internal external $external open_outputs $open"
if {$external != 11828 || $internal != 2230 || $open != 288} {error "unaccounted signals"}
if {$with_power} {
  foreach pdn {VDD VSS} {
    set supply [$::sg_block findNet $pdn]
    set terms [$supply getITerms]
    if {[llength $terms]!=2 || ![llength [$supply getSWires]]} {error "disconnected supply $pdn"}
    puts "CHANNEL_POWER $pdn [llength $terms] macros [llength [$supply getSWires]] special wires"
  }
  write_db /tmp/channel/place.odb
  puts "CHANNEL_POWER_PLACED"
  exit
}
write_db /tmp/channel/place.odb
source /proj/flow/npu_channel_wires.tcl
sg_draw
write_db /tmp/channel/signals.odb
write_def /tmp/channel/npu_channel_trial.def
puts "CHANNEL_WIRES_SAVED"
