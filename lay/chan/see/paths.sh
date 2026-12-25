#!/bin/bash
# Worst paths by groups: [CORNER=TT|SS|FF] paths.sh <run> <step without .odb> [number of groups] [pin or port to report in full ...]
# Without CORNER: typical, with the constraints the step has written. With CORNER: the models of this corner and flow/constraint.sdc, as in the sign-off,
# only the wires are estimated from the placement.
# MODELS=<folder with the models of the cores>: then <run> is the folder of the database.
# WHATIF=1: the newest models of the cores (chan/early, else chan/outl2) on the cells of an older trial, clock ideal: every register, also those inside
# the cores, ticks at 0. Says which ways are too slow for the real pins before a new trial is made.
S=@ROOT@/lay; run=$1 st=$2 n=${3:-25}; shift 3; R=$S/runs/$run/results/asap7/hbf_base_die_ch/base c=${CORNER:-TT}
L=$(for f in AO_RVT_${c}_nldm_211120.lib.gz INVBUF_RVT_${c}_nldm_220122.lib.gz OA_RVT_${c}_nldm_211120.lib.gz SEQ_RVT_${c}_nldm_220123.lib SIMPLE_RVT_${c}_nldm_211120.lib.gz; do echo -n "/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_$f "; done)
V=; [ -n "$MODELS" ] && R=$run M=$(echo $MODELS/*) || M=$(python3 -c "import json; print(json.load(open('$S/jobs/$run.json'))['kv']['MACROS'])"); for m in $M; do b=$(ls $m/results/asap7 | head -1)
  [ -n "$WHATIF" ] && { m=$S/chan/outl2/$b; [ -f $S/chan/early/$b/views/${b}_$c.lib ] && m=$S/chan/early/$b; D="$D $m/views/${b}_$c.lib"; }
  V="$V -v $m:/macros/$b:ro"
  [ -n "$CORNER$WHATIF" ] && L="$L /macros/$b/views/${b}_$c.lib" || L="$L /macros/$b/results/asap7/$b/base/${b}_typ.lib"; done
[ -n "$WHATIF" ] && python3 $S/chan/libsum.py -d $D > $S/chan/see/whatif_depths.txt
k=chan_paths$CORNER$WHATIF; docker rm -f $k > /dev/null 2>&1
docker run --rm --name $k --memory 1000m --memory-swap 1000m --cpu-shares 16384 $V -v $R:/r:ro -v $S/chan/see:/s:ro -v $S/flow:/proj/flow:ro ${CORNER:+-e CORNER=$CORNER} ${WHATIF:+-e WHATIF=1} -e DESIGN_NAME=hbf_base_die_ch -e CLK_PS=1000 -e CLK_PORT=lclk \
  -e "LIBS=$L" -e ODB=/r/$st.odb -e SDC=/r/$(cd $R; ls $st.sdc 2>/dev/null || echo 3_place.sdc) -e TOPN=$n ${1:+-e "PATH_TO=$*"} openroad/orfs:latest /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -exit -no_init -no_splash /s/paths.tcl 2>&1 | grep -v "WARNING\|LEF file\|^$"
