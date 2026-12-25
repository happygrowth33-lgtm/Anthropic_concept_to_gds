#!/bin/bash
# Do the finished RTL of all parts and the strip fit together? Lint of the complete strip without black boxes: only errors and wrong widths at the
# ports of the parts count. Use: chan/real.sh [-G<parameter>=<value> ...]
S=@ROOT@ R=lay/rtl_chan; export PATH=$S/eda/bin:$PATH; cd $R
pk="rtl/hbf_ecc/bch_code_pkg.sv $(ls rtl/hbf/hbf_pkg.sv rtl/hbf/hbf_mgt_pkg.sv rtl/hbf/hbf_csr_pkg.sv rtl/hbf/hbf_boot_pkg.sv rtl/hbf/hbf_wr_pkg.sv)"
hb=$(ls rtl/hbf/*.sv rtl/hbf_ecc/bch_*.sv | grep -v "_pkg.sv\|hbf_base_die\|hbf_sbreg\|strip_boxes")
nice verilator --lint-only -Wno-fatal -Wall -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM -Wno-PINCONNECTEMPTY -Wno-BLKSEQ -Wno-DECLFILENAME --top-module hbf_channel "$@" rtl/ram_1r1w.sv $pk $hb > lay/chan/real.log 2>&1
echo "rc $?"; grep -h "^%Error\|^%Warning-\(WIDTH\|PIN\|UNDRIVEN\|IMPLICIT\|MULTIDRIVEN\|LATCH\)" lay/chan/real.log | sed "s#$R/##" | cut -c1-230 | sort | uniq -c | sort -rn | head -40
