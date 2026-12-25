include /proj/flow/npu_hard.mk
# hard macro at 55 to 60 % after synthesis: the placer has to be allowed more than its usual 60 %
export PLACE_DENSITY_LB_ADDON = 0.08
# eight on top of each other in attn_group: every pin has its exact place, so that the beats run straight from row to row
export IO_CONSTRAINTS =
