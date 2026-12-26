# attn_turn has no clock of its own. A word comes at the latest 330 ps after the tick (attn_group.sdc) and has to be out after 650 (320 ps path + 2 x 200 ps neighbour margin = 720 ps).
set_max_delay 720 -ignore_clock_latency -from [all_inputs] -to [all_outputs]
set_load 25 [all_outputs]
