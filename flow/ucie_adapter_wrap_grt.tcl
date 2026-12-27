source /proj/flow/host_ports.tcl
# The archived clock tree predates the M5 extension in pdn_post.tcl.
source /proj/flow/strap_ends.tcl
puts "Adapter M5 extensions: [strap_ends]"
if {[strap_ends 0]} { error "An M5 strap still ends too early" }
# Keep 10% of M6 in reserve. Two adjacent horizontal edges over the
# retry SRAM at x = 345 um each needed one more track at 25%.
set_global_routing_layer_adjustment M6 0.10
