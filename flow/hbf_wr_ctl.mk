# hbf_wr_ctl: level-2 core, hard macro hbf_wr_dir, 12 memories, hbf_wr_in and hbf_wr_ans as flat cells
CORE_W = 190.08
CORE_H = 241.92
include /proj/flow/hbf_wr_cores.mk
# v2, extracted: one wire of 150 um side by side with others had 329 ps in place of the 176 of global routing; hold 20 ps less than there
export SLEW_MARGIN       = 55
export HOLD_SLACK_MARGIN = 40
