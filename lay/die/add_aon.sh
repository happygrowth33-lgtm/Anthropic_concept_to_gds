#!/bin/bash
# the always-on part into the queue; arguments go to lay.py, e.g. --tag v2 --fresh
S=$S; R=rtl/hbf
python3 lay/flow/lay.py add hbf_die_aon 5000 FILES="$R/hbf_pkg.sv $R/hbf_csr_pkg.sv $R/hbf_sbreg_pkg.sv $R/hbf_die_pkg.sv $R/hbf_sync.sv $R/hbf_sync_rst.sv $R/hbf_rst.sv $R/hbf_aon.sv $R/hbf_die_aon.sv" \
  GATE=1 HARD="30.24 198.72" TOP_LAYER=M7 IO_LATENCY=200 CHECK_PS=5000 --src lay/rtl_die --prio 80 --mem 900 --steps "finish abstract signoff gates picture" "$@"
