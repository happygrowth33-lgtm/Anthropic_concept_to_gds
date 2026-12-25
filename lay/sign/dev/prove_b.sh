#!/bin/bash
S=$S; cd lay/flow; export ORFS_FLOW=lay/sign/kit MDRC=lay/sign/dev/libmdrc_b.so; P=$S/eda/bin/python3
G=lay/runs/hbf_rd_dir_asap7_900_PL_LG7_cg_hard/results/asap7/hbf_rd_dir/base/6_final.gds
cp drc_prove.py mdrc.py lay/sign/dev/pb/; cd lay/sign/dev/pb
$P drc_prove.py ops 200 11 > ../b_ops.txt 2>&1
$P drc_prove.py wild 500 12 > ../b_wild.txt 2>&1
$P drc_prove.py layout $G 60 1.6 30 13 > ../b_layout.txt 2>&1
$P drc_prove.py layout $S/pnr/pe_row_asap7_1000/results/asap7/pe_row/base/6_final.gds 60 2.0 12 14 > ../b_row.txt 2>&1
$P drc_prove.py plain $G 60 3.0 > ../b_plain.txt 2>&1
