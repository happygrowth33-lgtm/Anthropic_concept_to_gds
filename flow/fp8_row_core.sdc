# Operands come from a RAM (251 ps, assumed) through the choice of the bank; probabilities over up to four rows; the way of the sums and
# of the addresses ends at a RAM behind one more multiplexer; the scores go to an exponential unit up to four rows away.
set_input_delay  [expr {0.42 * $clk_period}] -clock io [get_ports {m_rdata*}]
set_input_delay  [expr {0.35 * $clk_period}] -clock io [get_ports {p_i* d_i*}]
set_output_delay [expr {0.35 * $clk_period}] -clock io [get_ports {m_sum* m_we m_wbank m_waddr* m_re m_rbank m_raddr*}]
set_output_delay [expr {0.45 * $clk_period}] -clock io [get_ports {y_v y_att y_j0 y_msk y[*] m_sel}]
