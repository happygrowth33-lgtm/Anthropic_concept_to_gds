#!/bin/bash
# Puts the RTL of the strip together in lay/rtl_chan: the shared repository, the versions of the other layout engineers for their blocks, then
# the files of the strip itself (chan/rtl). Prints what differs from the shared repository. Use: chan/sync.sh
S=@ROOT@ M=this repository
R=lay/rtl_chan
mkdir -p $R; rm -rf $R/rtl $R/tb; cp -rp $M/rtl $M/tb $R/; [ -d $R/third_party ] || cp -rp $M/third_party $R/
# rtl/ucie is not in the shared folder yet, it stands in the repository
[ -d $M/rtl/ucie ] || { cp -rp $S/en_repo/rtl/ucie $R/rtl/; cp -rp $S/en_repo/tb/ucie $R/tb/; }
while read who files; do (cd lay/rtl_$who && for f in $files; do [ -f $f ] && cp -p $f $R/$f; done); done < lay/chan/overlay.txt
cp -p lay/chan/rtl/*.sv $R/rtl/hbf/
diff -rq $M/rtl $R/rtl | sed 's/^Only in/new:/; s/^Files \(.*\) and .* differ/changed: \1/' | sed "s#$M/##; s#$R/##"
mkdir -p $R/rtl/lay; cp -p lay/chan/outl2/boxes.sv $R/rtl/lay/strip_boxes.sv      # black boxes of the macros, for the synthesis of the strip only
cp -rp lay/chan/bench/hbf_strip $R/tb/; cp -p lay/chan/files.txt $R/tb/hbf_strip/; cp -p lay/chan/outl2/boxes.sv $R/tb/hbf_strip/boxes.sv; cp -p lay/chan/rtl/hbf_base_die_ch.sv $R/tb/hbf_strip/ref.sv      # the strip beside its netlist
python3 lay/chan/tb_patch.py $R
