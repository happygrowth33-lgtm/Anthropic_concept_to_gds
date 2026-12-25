#!/bin/bash
# one corner of the draft sign-off on a finished run, results beside the draft
S=$S; R=lay/runs/$1; b=$2; c=$3; io=$4
docker run --rm --cpus 2 --memory 2500m -v lay/sign/dev:/d:ro -v $R/results:/work/results:ro -v lay/sign/dev/w1/views:/work/views -v $R/src:/proj:ro -e NODE=asap7 -e BLOCK=$b -e CORNER=$c -e CLK_PS=900 -e IO_LATENCY=$io openroad/orfs:latest /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /d/signoff_new.tcl 2>&1 | grep -vE 'WARNING|^$'
