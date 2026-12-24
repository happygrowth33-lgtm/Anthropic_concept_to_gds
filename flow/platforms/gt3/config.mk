# GT3 (3 nm GAAFET, Georgia Tech) for OpenROAD-flow-scripts. Not an official
# platform: adapted from gt2n, which has the same metal stack and row height.
# Run get_gt3.sh first. Typical corner only (0.7 V, 25 C), rails but no power grid.
export PROCESS = 3

export TECH_LEF        = $(PLATFORM_DIR)/lef/gt3_tech.lef
export SC_LEF          = $(PLATFORM_DIR)/lef/gt3_std_cell_lvt.lef
export ADDITIONAL_LEFS += $(PLATFORM_DIR)/lef/gt3_std_cell_rvt.lef $(PLATFORM_DIR)/lef/gt3_tie.lef
export LIB_FILES       = $(PLATFORM_DIR)/lib/gt3_lvt_tt_0p7v25c.lib \
                         $(PLATFORM_DIR)/lib/gt3_rvt_tt_0p7v25c.lib \
                         $(PLATFORM_DIR)/lib/gt3_tie.lib $(ADDITIONAL_LIBS)
export GDS_FILES       = $(PLATFORM_DIR)/gds/gt3_6t_std_cell_lvt.gds \
                         $(PLATFORM_DIR)/gds/gt3_6t_std_cell_rvt.gds $(ADDITIONAL_GDS)
export GDS_ALLOW_EMPTY = gt3_6t_tie.*

export DONT_USE_CELLS  = gt3_6t_filler_x1 gt3_6t_tiehigh_abstract gt3_6t_tielow_abstract
export FILL_CELLS      = gt3_6t_filler_x1

export SYNTH_MINIMUM_KEEP_SIZE ?= 10000
export TIEHI_CELL_AND_PORT   = gt3_6t_tiehigh_abstract Y
export TIELO_CELL_AND_PORT   = gt3_6t_tielow_abstract Y
export MIN_BUF_CELL_AND_PORTS = gt3_6t_buf_x1_lvt A Y
export LATCH_MAP_FILE   =
export CLKGATE_MAP_FILE = $(FLOW_HOME)/platforms/gt2n/cells_clkgate.v
export ADDER_MAP_FILE   =
export ABC_DRIVER_CELL  = gt3_6t_buf_x1_lvt
export ABC_LOAD_IN_FF   = 2.0

export PLACE_SITE    = gt3v1
export IO_PLACER_H  ?= M2
export IO_PLACER_V  ?= M3
export GLOBAL_CONNECT_TCL ?= $(FLOW_HOME)/platforms/gt2n/global_connect.tcl
export PDN_TCL       ?= $(PLATFORM_DIR)/pdn.tcl
export TAPCELL_TCL   ?= $(PLATFORM_DIR)/tapcell.tcl
export PLACE_DENSITY ?= 0.40

export MIN_ROUTING_LAYER     = M2
export MIN_CLK_ROUTING_LAYER = M3
export GLOBAL_ROUTE_USE_CUGR ?= 1
export FASTROUTE_TCL ?= $(FLOW_HOME)/platforms/gt2n/fastroute.tcl

export KLAYOUT_TECH_FILE = $(FLOW_HOME)/platforms/gt2n/gt2.lyt
