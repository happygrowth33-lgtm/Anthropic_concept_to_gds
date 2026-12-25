#!/bin/bash
# add_band.sh <ODD> <prio> [<option of lay.py> ...]: a band between two PHYs and two strips into the queue
S=$S; o=$1 p=$2; shift 2
python3 lay/flow/lay.py add hbf_die_band 1000 FILES="rtl/hbf/hbf_die_pkg.sv rtl/hbf/hbf_die_band.sv" \
  PARAMS="ODD $o" HARD="1296 198.72" TOP_LAYER=M7 --src lay/rtl_die --prio $p --mem 2800 --steps "finish abstract signoff gates picture" "$@"
