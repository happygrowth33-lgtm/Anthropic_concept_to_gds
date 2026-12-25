# Cores of the NPU (npu): the reset may take up to four cycles to every register. After it nothing moves until the first command, and what settles
# by itself (a ready that goes up) may do so in any cycle.
foreach p {rst_n link_rst_n} { if {[llength [get_ports -quiet $p]]} {
  set_multicycle_path 4 -setup -from [get_ports $p]
  set_multicycle_path 3 -hold  -from [get_ports $p]
} }
