#!/bin/bash
# sweep.sh: old and new chan_dma_wr (b_old, b_new) with lost links: long and short resets of the own end, quick and slow HBM
cd $S/dbg/chip/two_work/sceptic/dmalost
run() { timeout 60 $1/Vtb_dma_lost2 +seed=$2 +loss=$3 +stall=$4 +rst=$5 +hbm=$6 +pages=250 +verilator+seed+$2 2>&1 | grep -E "^seed|a_place" | sed "s/^/$1 rst $5 hbm $6 seed $2: /" | cut -c1-520; }
for s in 1 2 3 4 5 6 7 8; do for v in b_old b_new; do run $v $s 0 0 0 300; run $v $s 1 -1 -1 300; run $v $s 1 0 -1 300; done; done
for r in 16 20 24 28 32 36 40 48 64; do for s in 11 12 13 14 15 16; do run b_new $s 1 0 $r 300; done; done
for s in 21 22 23 24 25 26; do run b_old $s 1 0 16 300; run b_new $s 1 0 64 10; done
echo END
