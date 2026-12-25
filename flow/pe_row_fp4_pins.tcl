# pe_row_fp4 as a hard macro. What goes to a neighbour leaves at the place where the same macro
# takes it in: weights from top to bottom, results from bottom to top, activations from left to
# right. Macros side by side then connect with straight wires. The clock comes from the left.
set pairs {}
foreach {from to n} {w_i w_o 512 sw_i sw_o 64 tok_i tok_o 7 y y_i 232 x_i x_o 64 sx_i sx_o 8} {
  for {set i 0} {$i < $n} {incr i} { lappend pairs "${from}\[$i\]" "${to}\[$i\]" }
}
foreach {from to} {v_i v_o first_i first_o last_i last_o y_v yv_i} { lappend pairs $from $to }
set_io_pin_constraint -mirrored_pins $pairs
set_io_pin_constraint -pin_names {w_i[*] sw_i[*] tok_i[*] v_i first_i last_i y[*] y_v} -region top:*
set_io_pin_constraint -pin_names {x_i[*] sx_i[*] rst_n} -region left:*
# half way up: the tree of the group then reaches all rows over equal ways, and ours starts in the middle
set_io_pin_constraint -pin_names {clk} -region left:45-47
