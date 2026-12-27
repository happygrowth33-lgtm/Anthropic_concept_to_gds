# attn_tile: network side as in attn_head.sdc (its budgets are those of the head)
set_input_delay  [expr {0.40 * $clk_period}] -clock io [get_ports {kd_* x_valid x_bank x_row* x_addr* x_data* p_valid* p_data*}]
set_false_path -from [get_ports {cfg_*}]
source /proj/flow/npu_cores.sdc

# A Liberty clock-to-output arc stops propagation at each macro boundary.
# The trunk buffers clk to the head and every column. Each spine forwards
# that column clock to two groups. Only one output pair is loaded, depending
# on whether the column runs up or down (attn_tile.sv, UP = c % 2).
proc tile_clocks {} {
  set pins [get_pins -hierarchical * -filter {name =~ ck_*}]
  set head 0
  set columns 0
  set groups 0
  foreach p $pins {
    set path [get_full_name $p]
    if {[regexp {^u_trunk/ck_c\[([0-9]+)\]$} $path -> col]} {
      create_generated_clock -name col_$col -source [get_ports clk] -divide_by 1 $p
      incr columns
    } elseif {$path eq "u_trunk/ck_h"} {
      create_generated_clock -name head -source [get_ports clk] -divide_by 1 $p
      incr head
    }
  }
  foreach p $pins {
    if {![regexp {^col\[([0-9]+)\]\.u_spine/ck_([ul])\[([01])\]$} [get_full_name $p] -> col half up]} { continue }
    if {$up != $col % 2} { continue }
    set src [get_pins [format {col[%d].u_spine/clk} $col]]
    create_generated_clock -name grp_${col}_$half -source $src -divide_by 1 $p
    incr groups
  }
  if {$head != 1 || !$columns || $groups != 2 * $columns} {
    error "attn_tile clock pins: $head head, $columns columns, $groups groups"
  }
}
tile_clocks
