#!/bin/bash
# add.sh <port|dir|core|trial> [more arguments of lay.py add]: my runs, always with the same settings. trial: the core with a stand-in for the decoder.
# KV="KEY=value ..." for the core: more settings for make
S=$S; cd $S/lay || exit 1; w=$1; shift; H=rtl/hbf; A="$H/hbf_pkg.sv $H/hbf_rr.sv"
PORT=hbf_rd_port_asap7_900_PL_LG7XD3_cg_hard_p3 DIR=hbf_rd_dir_asap7_900_PL_LG7NP_Q0LAT_Q0_cg_hard_p3 DEC=${DEC:-hbf_ecc_dec_asap7_900_TAG_W7_cg_hard_d1}
CORE="$A $H/hbf_scr.sv $H/hbf_rd_xbar.sv $H/hbf_rd_sense.sv $H/hbf_rd_fill.sv $H/hbf_rd_core.sv"
case $w in
  port) python3 flow/lay.py add hbf_rd_port 900 FILES="$A $H/hbf_fifo.sv $H/hbf_rd_port.sv" PARAMS="PL_LG 7 XD 3" GATE=1 HARD="105.84 86.4" IO_LATENCY=170 --src lay/rtl_read --prio 90 --mem 1300 --tag p3 "$@" ;;
  dir) python3 flow/lay.py add hbf_rd_dir 900 FILES="$A $H/hbf_fifo.sv $H/hbf_rd_plane.sv $H/hbf_rd_dir.sv" PARAMS="PL_LG 7 NP_Q 0 LAT_Q 0" GATE=1 HARD="86.4 86.4" IO_LATENCY=145 --src lay/rtl_read --prio 90 --mem 1100 --tag p3 "$@" ;;
  core) python3 flow/lay.py add hbf_rd_core 1000 FILES="$CORE" GATE=1 MACROS="$PORT $DIR $DEC" RAMS=lay/read/rams IO_LATENCY=600 $KV --src lay/rtl_read --prio 90 --mem 3000 "$@" ;;
  trial) T=lay/read/stand; python3 flow/lay.py add hbf_rd_core 1000 FILES="$CORE" GATE=1 MACROS="$PORT $DIR $T/hbf_ecc_dec" RAMS=lay/read/rams IO_LATENCY=600 $KV --src lay/rtl_read --prio 90 --mem 2000 "$@" ;;
esac
