#!/bin/bash
# Lint of the whole engine with its bench, two channels of four rows.
S=$S; cd lay/rtl_npu
O="$(ls rtl/engine/*.sv | grep -v eng_pkg) $(ls rtl/vec/*.sv rtl/*.sv) rtl/npu/*.sv"
PATH=$S/eda/bin:$PATH verilator --lint-only --timing --assert -Wall -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM -Wno-PINCONNECTEMPTY -Wno-BLKSEQ -Wno-DECLFILENAME rtl/engine/eng_pkg.sv $O \
  tb/engine/ch_model.sv tb/hbf_ch_model.sv tb/hbm_model.sv tb/engine/tb_engine.sv --top-module tb_engine -GROWS=4 -GNCH=2 2>&1
