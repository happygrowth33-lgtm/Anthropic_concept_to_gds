#!/bin/bash
# ways.sh <folder under read/try with now.odb, now.sdc, branches.txt> <corner>: the measuring process of clock_sched.tcl alone (750 MB)
S=$S; m=(); for r in hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3 hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3 hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1; do m+=(-v lay/runs/$r:/macros/${r%%_asap7*}:ro); done
exec docker run --rm --name read_ways --cpus 1 --cpu-shares 18432 -m 1000m -v lay/flow:/proj/flow:ro -v lay/read/try:/out -v lay/read/rams:/rams:ro "${m[@]}" -e DIR=/out/$1 -e CORNER=$2 -e CLOCK=clk -e WIRES=/proj/flow/long_wires_rc.tcl openroad/orfs:latest \
  timeout 2400 /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /proj/flow/clock_sched_ways.tcl
