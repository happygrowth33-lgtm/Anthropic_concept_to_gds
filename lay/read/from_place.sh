#!/bin/bash
# from_place.sh <old run of the core> <new tag>: a new run that starts from the placement of an old one; then add.sh core --tag <new tag> with KV="GRID=1 ..." goes on with the clock tree
S=$S; o=lay/runs/$1; n=lay/runs/hbf_rd_core_asap7_1000_cg_$2; [ -d $o ] && [ ! -e $n ] || { echo "no $o, or $n is there"; exit 1; }
mkdir -p $n; tar -C $o --exclude='4_*' --exclude='5_*' --exclude='6_*' --exclude='*failed*' --exclude=sched --exclude=room -cf - results objects logs reports | tar -C $n -xf -; du -sh $n
