# attn_turn has no clock of its own. A word comes at the latest 330 ps after the tick (attn_group.sdc) and has to be out after 650.
set_max_delay 320 -ignore_clock_latency -from [all_inputs] -to [all_outputs]
set_load 25 [all_outputs]
