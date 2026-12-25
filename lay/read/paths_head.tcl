# first part of paths.tcl: libraries, layout, wires
set corner [expr {[info exists ::env(CORNER)] ? $::env(CORNER) : "TT"}]; set block $::env(BLOCK); set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set l $plat/lib/NLDM/asap7sc7p5t
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib] { read_liberty $f }
foreach m $::env(MACROS) { read_liberty /macros/$m/views/${m}_$corner.lib }
foreach f [glob -nocomplain /rams/*_$corner.lib] { read_liberty $f }
set r /work/results/asap7/$block/base/$::env(STAGE)
read_db $r.odb; read_sdc $r.sdc
source /flow/long_wires_rc.tcl
# PLACES="<netlist> <places>" of room_place.py in read/room: how would the ways be with these places?
if {[info exists ::env(PLACES)]} {
  lassign $::env(PLACES) nf pf; set f [open /read/room/$nf]; set g [open /read/room/$pf]; set k 0
  while {[gets $f l] >= 0} { if {[string index $l 0] eq "C"} { set at([lindex [split $l] 3]) [gets $g] } }
  close $f; close $g
  foreach i [[ord::get_db_block] getInsts] { set n [string map {\\ {} { } _} [$i getName]]; if {[info exists at($n)] && ![$i isFixed]} { $i setLocation {*}$at($n); incr k } }
  puts "$k cells moved"; unset at
}
# before the clock tree: a macro gets the clock earlier by its own tree, as the plan will do it
if {![info exists ::env(NOLAT)] && [string match 3_* $::env(STAGE)] && [file exists /flow/${block}_depths.txt]} {
  set f [open /flow/${block}_depths.txt]; while {[gets $f l] >= 0} { if {[llength $l] >= 2 && [lindex $l 1] > 0} { set early([lindex $l 0]) [lindex $l 1] } }; close $f
  set f [open $r.sdc]; set all [expr {[regexp {set_clock_latency ([-\d.]+) \[get_clocks \{?clk\}?\]} [read $f] x v] ? $v : 0}]; close $f        ;# the latency that the constraints give to all registers
  foreach i [[ord::get_db_block] getInsts] { set m [[$i getMaster] getName]; if {[info exists early($m)]} { set_clock_latency [expr {$all - $early($m)}] [get_pins "[$i getName]/clk"] } }
  puts "macros get the clock at $all ps less [array get early]"
}
estimate_parasitics -placement
