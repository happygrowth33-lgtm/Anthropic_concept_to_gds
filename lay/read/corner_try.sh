#!/bin/bash
# corner_try.sh <folder under read/try> "<corners>" <ps>: corner_try.tcl in a container of 1 GB
S=$S; m=(); for r in hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3 hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3 hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1; do m+=(-v lay/runs/$r:/macros/${r%%_asap7*}:ro); done
exec docker run --rm --name read_corner --cpus 1 --cpu-shares 18432 -m 1000m -v lay/flow:/proj/flow:ro -v lay/read/try:/out -v lay/read:/read:ro -v lay/read/rams:/rams:ro "${m[@]}" -e DIR=/out/$1 -e "CORNERS=$2" -e WANT=$3 -e CLOCK_PLAN=/proj/flow/hbf_rd_core_clock.tcl -e WIRES=/proj/flow/long_wires_rc.tcl openroad/orfs:latest \
  timeout 2400 /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /read/corner_try.tcl
