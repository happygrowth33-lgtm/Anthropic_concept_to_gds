# hbf_blk: level-2 core, 15 memories and the logic of hbf_blk_core
CORE_W = 146.88
CORE_H = 518.4
include /proj/flow/hbf_wr_cores.mk
# v3, extracted: hold +13.2 ps at TT and +2.6 at FF with a reserve of 30
export HOLD_SLACK_MARGIN = 40
