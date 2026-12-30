# Retain unrelated routing. Only detach original target nets on a copy.
source /tmp/diag/remaining/check.tcl
read_sdc /tmp/in/6_final.sdc
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
set_routing_layers -signal M2-M7 -clock M2-M7
foreach layer {M2 M3 M4 M5 M6 M7} {set_global_routing_layer_adjustment $layer 0.125}
dict for {name net} $todo {
    if {[$net getWire] ne "NULL" || [$net getSigType] ne "SIGNAL"} {error "changed net $name"}
    $net clearGuides
    grt::add_net_to_route $net
}
if {[dict size $todo]!=6205} {error "unexpected reroute targets"}
puts "ECO_GROUP [dict size $todo]"
global_route -congestion_iterations 20 -congestion_report_file /tmp/out/congestion.rpt -verbose
dict for {name net} $todo {
    if {![llength [$net getGuides]]} {error "missing guides for $name"}
}
puts "GUIDED [dict size $todo]"
write_db /tmp/out/guide.odb
write_sdc -no_timestamp /tmp/out/guide.sdc
puts "GUIDE_READY"
