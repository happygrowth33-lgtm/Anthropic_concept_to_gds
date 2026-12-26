#!/bin/bash
# Voltage drop of the published FP4 group (32 rows, layout of the review's state) with flow/drop.tcl: first with the power that each row has in its own sign-off,
# then as it was computed before, rows without power. The second one is the planted fault: drop.json must name pe_row_fp4 under macros_without_power,
# and judge.py then does not accept the block.   old_group.sh -> old_group/drop_1.json, drop_2.json (5 minutes, 2.5 GB)
S=$S; O=lay/sign/ir/old_group; F=lay/flow; mkdir -p $O/w $O/proj/flow
cp $F/busy.tcl $F/constraint.sdc $F/pe_group_fp4.sdc $O/proj/flow/; sed 's/views\/${m}_TT.lib/views\/${m}_TT.blib/' $F/drop.tcl > $O/proj/flow/drop.tcl      # the old row has a binary model
for t in 1 2; do
  [ $t = 1 ] && cp $S/clone1/results/layout/pe_row_fp4_macro_signoff_TT.txt $O/m/pe_row_fp4/signoff_TT.txt || rm -f $O/m/pe_row_fp4/signoff_TT.txt
  docker run --rm --name sign_drop --memory 2500m --cpus 1 --cpu-shares 16384 -v $S/pnr14/pe_group_fp4_asap7_1000/results:/work/results:ro -v $O/w:/work -v $O/proj:/proj:ro -v $O/m:/macros:ro \
    -e MACROS=pe_row_fp4 -e BLOCK=pe_group_fp4 openroad/orfs:latest /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_splash /proj/flow/drop.tcl > $O/out_$t.txt 2>&1
  cp $O/w/drop.json $O/drop_$t.json; cat $O/drop_$t.json
done
