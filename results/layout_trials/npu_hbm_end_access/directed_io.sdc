# Scope the data buses in npu_hbm_end.sdc to their indexed bits.
# hw_data outputs and hd_data inputs are on the opposite interface.
source /proj/flow/npu_joint.sdc
foreach {pattern dim} {{hw_d[*]} 2048 {hd_d[*]} 2048 {dm*} 328 {um*} 136 {ul_v*} 4 hw_v 1} {
    set actual [llength [get_ports $pattern]]
    if {$actual != $dim} {error "unexpected $pattern width $actual"}
}
joint_in  500 {hw_d[*] dm*}
joint_in  280 {hw_v}
joint_out 500 {hd_d[*] um*}
joint_out 280 {ul_v*}
source /proj/flow/npu_cores.sdc
puts "DIRECTED_IO_OK 2048 2048 328 136 4 1"
