# Trial image of the shell: block design to bitstream, Vivado 2022.2, part xck26-sfvc784-2LV-c, no window.
#
#   vivado -mode batch -source build.tcl -tclargs <output folder> [<folder with the board definitions>]
#
# Leaves in <output folder>: xs-shell.bit, xs-shell.bit.bin (for xmutil), the reports, and the project. pack.sh makes the folder for the board from it.
# Ends with an error (exit code 1) on: missing board definition, a memory range that the port does not reach, negative slack, unrouted nets, latches, DRC errors.
#
# NEVER RUN: nobody who wrote this has Vivado. README.md says for every command where it comes from.

if {$argc < 1 || $argc > 2} {error "usage: build.tcl <output folder> \[<board definitions>\]"}
set here [file dirname [file normalize [info script]]]
set rtl  [file normalize [file join $here .. .. rtl shell]]
set out  [file normalize [lindex $argv 0]]
set part xck26-sfvc784-2LV-c
set mhz  50
set name xs-shell
file mkdir $out

# ---------------------------------------------------------------- project
if {$argc == 2} {set_param board.repoPaths [list [file normalize [lindex $argv 1]]]}
set board [get_board_parts -quiet "xilinx.com:kv260_som:part0:*" -latest_file_version]
if {[llength $board] != 1} {error "no definition of the board kv260_som; give its folder as the second argument"}
create_project xs_shell [file join $out project] -part $part -force
set_property board_part $board [current_project]
add_files [lsort [glob [file join $rtl *.sv]]]
add_files [file join $rtl xs_copy_top.v]
add_files -fileset constrs_1 [file join $here fan.xdc]
update_compile_order -fileset sources_1

# ---------------------------------------------------------------- block design
create_bd_design shell

# The processor: one port for the registers (HPM0, 128 bits), one for the memory (HP0 = "SAXIGP2", 128 bits), one clock, one reset.
# Both widths also stand in registers of the processor side that no bitstream sets: board/xs-shell.dts sets the same widths there (dry_run.tcl compares).
create_bd_cell -type ip -vlnv xilinx.com:ip:zynq_ultra_ps_e:3.4 ps
apply_bd_automation -rule xilinx.com:bd_rule:zynq_ultra_ps_e -config {apply_board_preset "1"} [get_bd_cells ps]
set_property -dict [list \
    CONFIG.PSU__USE__M_AXI_GP0 1 \
    CONFIG.PSU__USE__M_AXI_GP1 0 \
    CONFIG.PSU__USE__M_AXI_GP2 0 \
    CONFIG.PSU__USE__S_AXI_GP2 1 \
    CONFIG.PSU__MAXIGP0__DATA_WIDTH 128 \
    CONFIG.PSU__SAXIGP2__DATA_WIDTH 128 \
    CONFIG.PSU__FPGA_PL0_ENABLE 1 \
    CONFIG.PSU__CRL_APB__PL0_REF_CTRL__FREQMHZ $mhz \
] [get_bd_cells ps]

create_bd_cell -type module -reference xs_copy_top top
create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 rst
create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect:1.0 axi_ctl
create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect:1.0 axi_mem
set_property -dict [list CONFIG.NUM_SI 1 CONFIG.NUM_MI 1 CONFIG.NUM_CLKS 1] [get_bd_cells axi_ctl]
set_property -dict [list CONFIG.NUM_SI 1 CONFIG.NUM_MI 1 CONFIG.NUM_CLKS 1] [get_bd_cells axi_mem]

connect_bd_intf_net [get_bd_intf_pins ps/M_AXI_HPM0_FPD] [get_bd_intf_pins axi_ctl/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_ctl/M00_AXI]   [get_bd_intf_pins top/s_axi]
connect_bd_intf_net [get_bd_intf_pins top/m_axi]         [get_bd_intf_pins axi_mem/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_mem/M00_AXI]   [get_bd_intf_pins ps/S_AXI_HP0_FPD]

connect_bd_net [get_bd_pins ps/pl_clk0] \
    [get_bd_pins ps/maxihpm0_fpd_aclk] [get_bd_pins ps/saxihp0_fpd_aclk] \
    [get_bd_pins axi_ctl/aclk] [get_bd_pins axi_mem/aclk] \
    [get_bd_pins rst/slowest_sync_clk] [get_bd_pins top/clk]
connect_bd_net [get_bd_pins ps/pl_resetn0] [get_bd_pins rst/ext_reset_in]
connect_bd_net [get_bd_pins rst/interconnect_aresetn] [get_bd_pins axi_ctl/aresetn] [get_bd_pins axi_mem/aresetn]
connect_bd_net [get_bd_pins rst/peripheral_aresetn] [get_bd_pins top/rst_n]

# The fan hangs on a pin of the logic. The starter image steers it from a timer of the processor; here it always runs.
create_bd_port -dir O fan_en_b
create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 fan_on
set_property CONFIG.CONST_VAL 0 [get_bd_cells fan_on]
connect_bd_net [get_bd_pins fan_on/dout] [get_bd_ports fan_en_b]

# ---------------------------------------------------------------- addresses
# Registers: 64 KiB at 0xA0000000. Memory: the lower 2 GiB at 0 and the upper 2 GiB at 0x8_0000_0000 (the segment is 32 GiB long); without the second range half of Linux's pages are out of reach.
assign_bd_address -offset 0xA0000000 -range 64K -target_address_space [get_bd_addr_spaces ps/Data] [get_bd_addr_segs top/s_axi/*]
foreach {seg offset range} {HP0_DDR_LOW 0x000000000 0x80000000 HP0_DDR_HIGH 0x800000000 0x800000000} {
    set s [get_bd_addr_segs -quiet ps/SAXIGP2/$seg]
    if {[llength $s] != 1} {error "the memory port has no range $seg; for HP0_DDR_HIGH try CONFIG.PSU__DDR_HIGH_ADDRESS_GUI_ENABLE 1 and CONFIG.PSU__HIGH_ADDRESS__ENABLE 1 in the processor block"}
    assign_bd_address -offset $offset -range $range -target_address_space [get_bd_addr_spaces top/m_axi] $s
}
foreach seg {HP0_LPS_OCM HP0_QSPI} {
    set s [get_bd_addr_segs -quiet ps/SAXIGP2/$seg]
    if {[llength $s] == 1} {exclude_bd_addr_seg -target_address_space [get_bd_addr_spaces top/m_axi] $s}
}
validate_bd_design
save_bd_design

# What a wrong setting would hide until the board is there
set got [get_property CONFIG.PSU__CRL_APB__PL0_REF_CTRL__ACT_FREQMHZ [get_bd_cells ps]]
puts "CHECK clock of the logic: $got MHz"
if {$got > $mhz * 1.01} {error "the clock is $got MHz, not $mhz"}

# ---------------------------------------------------------------- synthesis to bitstream
set bd [get_files shell.bd]
set_property synth_checkpoint_mode None $bd
generate_target all $bd
add_files -norecurse [make_wrapper -files $bd -top]
set_property top shell_wrapper [current_fileset]
update_compile_order -fileset sources_1

synth_design -top shell_wrapper -part $part
report_utilization -hierarchical -file [file join $out utilization_synth.rpt]
set latches [get_cells -quiet -hierarchical -filter {REF_NAME =~ LD*E}]
if {[llength $latches] != 0} {error "latches: $latches"}
opt_design
place_design
phys_opt_design
route_design
write_checkpoint -force [file join $out routed.dcp]
report_utilization -file [file join $out utilization.rpt]
report_timing_summary -file [file join $out timing.rpt]
report_route_status -file [file join $out route.rpt]
report_drc -file [file join $out drc.rpt]

foreach {kind what} {max setup min hold} {
    set p [get_timing_paths -delay_type $kind -max_paths 1]
    if {[llength $p] != 1} {error "no $what path: is the clock constrained?"}
    set slack [get_property SLACK $p]
    puts "CHECK $what slack: $slack ns"
    if {$slack < 0} {error "$what slack is negative"}
}
set open [get_nets -quiet -hierarchical -filter {ROUTE_STATUS == UNROUTED || ROUTE_STATUS == PARTIAL || ROUTE_STATUS == CONFLICTS}]
if {[llength $open] != 0} {error "nets that are not routed: [lrange $open 0 9]"}

set bit [file join $out $name.bit]
write_bitstream -force $bit                                             ;# refuses by itself if the DRC has errors

# ---------------------------------------------------------------- the form that the kernel loads
set bif [file join $out $name.bif]
set f [open $bif w]
puts $f "all:\n{\n  \[destination_device = pl\] $bit\n}"
close $f
exec bootgen -arch zynqmp -process_bitstream bin -image $bif -w on -o $bit.bin >@ stdout 2>@ stdout
if {![file exists $bit.bin]} {error "bootgen left no $bit.bin"}
puts "PASS build: $bit.bin, [file size $bit.bin] bytes"
