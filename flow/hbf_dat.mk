# hbf_dat: level-2 core, hbf_wr_dat (11 memories, encoders, planes), hbf_cmd and hbf_boot_dat, all logic as flat cells
CORE_W = 209.952
CORE_H = 803.52
include /proj/flow/hbf_wr_cores.mk
# half of the 110 um under the memories are cells
export PLACE_DENSITY_LB_ADDON = 0.08
