# Standalone OpenROAD ECO. Retain untouched wires and allow no global overflow.
source /tmp/diag/insert.tcl
read_sdc /tmp/in/6_final.sdc
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
set_routing_layers -signal M2-M7 -clock M2-M7
foreach layer {M2 M3 M4 M5 M6 M7} {set_global_routing_layer_adjustment $layer 0.125}
set targets {}
foreach item $pairs {
    foreach net [lrange $item 1 2] {
        if {[$net getWire] ne "NULL" || [dict exists $targets [$net getName]]} {error "duplicate or stale wire"}
        $net clearGuides
        dict set targets [$net getName] $net
        grt::add_net_to_route $net
    }
}
if {[dict size $targets]!=5526} {error "wrong number of signals"}
puts "ECO_GROUP [dict size $targets]"
global_route -congestion_iterations 20 -congestion_report_file /tmp/out/congestion.rpt
dict for {name net} $targets {
    if {![llength [$net getGuides]]} {error "missing guides for $name"}
}
puts "GUIDED [dict size $targets]"
write_db /tmp/out/guide.odb
write_sdc -no_timestamp /tmp/out/guide.sdc
puts "GUIDE_READY"
