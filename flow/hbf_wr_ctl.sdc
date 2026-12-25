source /proj/flow/hbf_wr_cores.sdc
# Hold at the pins of hbf_wr_dir: its registers stand behind a tree of 170 ps, and between global routing and extraction such a short way loses 20 ps. v2 had
# -11 ps at FF at 4 of its pins. So the layout keeps 20 ps more there than elsewhere; the sign-off (it sets CORNER) counts without them.
if {![info exists ::env(CORNER)]} { set_clock_uncertainty -hold 20 [get_pins u_dir/clk] }
