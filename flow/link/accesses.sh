#!/bin/bash
# accesses.sh [tests of set bw, with commas]: how often the memories of the die end are really used, by a counter bound to every ram_1r1w (copy of the sources in build/lay_link_count)
S=${S:?the folder that holds lay/, build/ and eda/}; T=$S/build/lay_link_count; rm -rf $T/src; mkdir -p $T/src/results
for d in rtl tb third_party; do cp -r $d $T/src/$d; done
cat > $T/src/rtl/link/hbf_link_zcount.sv <<'V'
/* verilator lint_off MULTITOP */ /* verilator lint_off DECLFILENAME */ /* verilator lint_off PROCASSINIT */ /* verilator lint_off MULTIDRIVEN */
module ram_count #(parameter int AW = 1, parameter int DW = 1) (input wire clk, input wire we, input wire re);
    longint n = 0, w = 0, r = 0;
    always @(posedge clk) begin n++; if (we) w++; if (re) r++; end
    final $display("RAM %m %0d %0d %0d %0d %0d", AW, DW, n, w, r);
endmodule
bind ram_1r1w ram_count #(.AW(AW), .DW(DW)) u_count (.clk, .we, .re);
V
cd $T/src; for t in $(echo ${1:-bursts,writes_only,with_writes} | tr , ' '); do
  TESTCASE=$t BUILD_ROOT=$T/build RESULTS=$T/src/results JOBS=1 PATH=$S/eda/bin:$PATH nice -n 5 python tb/link/run.py bw HOST=model RX_W=168 WR_MO=0 > $T/$t.log 2>&1; echo "$t rc=$?"; export REUSE=1
done
