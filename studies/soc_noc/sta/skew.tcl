# How far the 128 wires of the routed strip differ, at one corner (no skew limit was given when it was laid out).
# The tool was free to put the two registers of a bit anywhere along the strip, so per bit the delays of the three
# pieces pin -> register, register -> register, register -> pin are added: the same total distance for every bit.
set corner $::env(CORNER)
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
set l $plat/lib/NLDM/asap7sc7p5t
set libs [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${corner}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${corner}_nldm_220122.lib.gz ${l}_SEQ_RVT_${corner}_nldm_220123.lib]
foreach f $libs { read_liberty $f }
read_db /work/6_final.odb
read_sdc /work/6_final.sdc
read_spef /work/6_final.spef
proc span {pe} { set p [get_property $pe points]; return [expr {[get_property [lindex $p end] arrival] - [get_property [lindex $p 0] arrival]}] }
foreach mode {max min} {
  set a {}
  for {set i 0} {$i < 128} {incr i} {
    # a handle of a path is only valid until the next search
    set d1 [span [lindex [find_timing_paths -path_delay $mode -from [get_ports d_i\[$i\]]] 0]]
    set d2 [span [lindex [find_timing_paths -path_delay $mode -from [get_pins a\[$i\]\$_DFF_P_/CLK]] 0]]
    set d3 [span [lindex [find_timing_paths -path_delay $mode -to [get_ports d_o\[$i\]]] 0]]
    lappend a [expr {$d1 + $d2 + $d3}]
    if {$i < 2 && $mode eq "max"} { puts "BIT $i $d1 $d2 $d3" }
  }
  set a [lsort -real $a]
  puts "SKEW $corner $mode bits [llength $a] smallest [lindex $a 0] median [lindex $a 64] largest [lindex $a end]"
}
exit
