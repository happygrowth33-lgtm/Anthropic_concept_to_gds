# Joints of the strip: a wire goes from the register in one block to the register in the next one, 744 um in all. Every block of the strip takes these
# procs, so what one gives is what the next one expects. Times in ps after the tick, which is the same moment in all blocks (npu_spine).
#   words: at the joint after 500 ps at the latest. Valid bits after 280, because each opens the clocks of 512 or 2,048 registers.
#   Earliest: a block takes words that change up to 40 ps before its own tick; so the ticks of two neighbours may differ by about 80 ps.
proc joint_k {} { set c [expr {[info exists ::env(CORNER)] ? $::env(CORNER) : "TT"}]; return [expr {$c eq "FF" ? 0.75 : $c eq "SS" ? 1.45 : 1.0}] }
proc joint_in  {ps ports} { set p [get_ports $ports]; set_input_delay -max $ps -clock io $p; set_input_delay -min [expr {-40 * [joint_k]}] -clock io $p }
proc joint_out {ps ports} { set_output_delay [expr {$::env(CLK_PS) - $ps}] -clock io [get_ports $ports] }
