# Inspect or apply the M4 window after the normal pin placement. Run on a copy before routing.
set block $::env(BLOCK)
set stage $::env(CHECKPOINT)
set root /tmp/runs/$::env(RUN_NAME)/results/asap7/$block/base
read_db $root/$stage.odb
set src [open /tmp/pins_window.tcl r]
set code [read $src]
close $src
set end [string first "# all signal ports:" $code]
if {$end <= 0} {error "unexpected pin-flow version"}
eval [string range $code 0 [expr {$end-1}]]
if {[$::pw_block getName] ne $block} {error "wrong input"}
set side [dict get [dict create hbf_dat left hbf_rd_core right] $block]
set safe [lmap k [pw_free $side M4 250 11] {expr {12+48*$k}}]
set fp [open /tmp/out/free_nm.txt w]
puts $fp [join $safe "\n"]
close $fp
puts "AVAILABLE $block $stage $side [llength $safe]"
if {![info exists ::env(PLAN)]} {exit}
if {$stage ne "4_cts"} {error "use before GRT"}
set plan [open /tmp/out/$::env(PLAN) r]
set assigned 0
set moved 0
while {[gets $plan row] >= 0} {
  lassign [split $row "\t"] pin original y
  if {$y ni $safe || [info exists used($y)] || [info exists seen($pin)]} {error "invalid plan: $row"}
  set used($y) 1
  set seen($pin) 1
  set bt [$::pw_block findBTerm $pin]
  if {$bt eq "NULL" || [llength [$bt getBPins]]!=1} {error "unexpected pin $pin"}
  set bx [lindex [[lindex [$bt getBPins] 0] getBoxes] 0]
  if {[[$bx getTechLayer] getName] ne "M4" || ([$bx yMin]+[$bx yMax])!=2*$original} {error "stale pin $pin"}
  if {$original!=$y} {
    pw_put $pin $side M4 [expr {$y/1000.0}]
    incr moved
  }
  incr assigned
}
close $plan
if {$assigned!=1425} {error "incomplete window"}
check_placement -verbose
write_abstract_lef -bloat_occupied_layers /tmp/out/$block.lef
write_db /tmp/out/4_cts.odb
puts "APPLIED $block $assigned $moved"
