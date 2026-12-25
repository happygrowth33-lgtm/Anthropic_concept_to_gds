# npu_link_host: the compute die's end of a UCIe link: no memory, few cells (about 11 % of the area), and 4,096 wires of the flits that move sideways
# by up to 460 um between the adapter above and the read lanes below
CORE_W = 641.952
CORE_H = 138.24
include /proj/flow/npu_cores.mk
export M5_PITCH      = 4.32
export PLACE_DENSITY = 0.25
