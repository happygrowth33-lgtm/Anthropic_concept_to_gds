#!/bin/bash
# Everything for one block, inside the container of OpenROAD-flow-scripts: started by flow/lay.py, one container per block.
#   /proj  the sources of this run (its own copy)     /work  the run     STEPS  what to do, in this order:
#   synth finish|eco|ends|straps [pins] abstract signoff gates picture      and in jobs of their own: read (lay.py read), connect sides lec rtl drc drop (lay.py check)
# /work/state always holds the last step, /work/steps all of them with their times.
cd /OpenROAD-flow-scripts/flow && source ../env.sh > /dev/null 2>&1
OR=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad PY=/opt/orfs-python/bin/python3
R=/work/results/$NODE/$BLOCK/base
say() { echo "$1 $(date -u +%m-%d_%H:%M:%S)" | tee -a /work/steps > /work/state.new; mv /work/state.new /work/state; }      # never half written
run() { "$@" >> /work/flow.log 2>&1 || { rc=$?; say "failed:$s:$rc"; exit $rc; }; }
look() { o=/work/$s.json; case $s in sim|read) a= ;; *) a=$o ;; esac; "$@" $a >> /work/flow.log 2>&1 || [ -s $o ] || { say "failed:$s:1"; exit 1; }; }      # a check that finds faults has done its work
mk() { run make DESIGN_CONFIG=/proj/flow/config.mk WORK_HOME=/work "$@"; }
: > /work/flow.log
for s in $STEPS; do
  say "run:$s"
  case $s in
    synth) mk synth; $OR -exit -no_init -no_splash /proj/flow/synth_sta.tcl 2>&1 | grep -vE 'WARNING|^$' > /work/synth_sta.txt ;;
    quick) mk cts ;;      # first phase of a layout: synthesis, placement, clock tree; see quick() in lay.py and flow/quick.py
    finish) mk finish; run $PY /proj/flow/mdrc.py pins $R/6_final.gds ;;      # ports as drawn metal, see mdrc.cpp
    eco) [ -s $R/5_2_route.odb ] || mk run RUN_SCRIPT=/proj/flow/eco.tcl      # hold repaired in a finished layout, a run of its own (lay.py eco)
      sed -i "s/wirelength\": -1}/wirelength\": $(grep -a 'Total wire length = ' /work/flow.log | tail -1 | grep -oE '[0-9]+' || echo 0)}/" /work/logs/$NODE/$BLOCK/base/5_2_route.json      # see eco.tcl
      for t in do-5_3_fillcell do-5_route do-finish do-gds; do mk $t; done; run $PY /proj/flow/mdrc.py pins $R/6_final.gds ;;
    ends) ENDS=1 run $OR -exit -no_init -no_splash /proj/flow/strap_ends.tcl      # a finished layout whose supply straps end too early (V5.M5.EN.1), a run of its own (lay.py ends): no cell and no signal moves
      for t in do-5_3_fillcell do-5_route do-finish do-gds; do mk $t; done; run $PY /proj/flow/mdrc.py pins $R/6_final.gds ;;
    straps) STRAPS=1 run $OR -exit -no_init -no_splash /proj/flow/strap_more.tcl      # a finished layout whose upper rows hang on the free end of M5 (voltage drop), a run of its own (lay.py straps): no cell and no signal moves
      for t in do-5_3_fillcell do-5_route do-finish do-gds; do mk $t; done; run $PY /proj/flow/mdrc.py pins $R/6_final.gds ;;
    pins) run $PY /proj/flow/mdrc.py pins $R/6_final.gds ;;
    abstract) mk do-generate_abstract ;;          # do-: from 6_final alone, whatever has become of the steps before it
    signoff) mkdir -p /work/views
      for c in ${CORNERS:-TT SS FF}; do
        CORNER=$c $OR -exit -no_init -no_splash /proj/flow/signoff.tcl 2>&1 | grep -vE 'WARNING|^$' > /work/signoff_$c.txt
        [ "${PIPESTATUS[0]}" = 0 ] || { say "failed:signoff_$c:1"; exit 1; }
      done ;;
    gates) run bash /proj/flow/gates_in.sh ;;
    picture) run $PY /proj/flow/render_gds.py $NODE $R/6_final.gds /work/$BLOCK.png ${PX:-12}; gzip -9 -n -c $R/6_final.gds > /work/$BLOCK.gds.gz ;;
    drc) look $PY /proj/flow/drc_asap7.py $R/6_final.gds ;;
    sides) look $PY /proj/flow/pin_sides.py $BLOCK $R/$BLOCK.lef ;;
    connect) LEFS="$(for m in $MACROS; do echo /macros/$m/results/$NODE/$m/base/$m.lef; done) $(ls /rams/*.lef 2> /dev/null) $R/$BLOCK.lef" look $PY /proj/flow/connect.py $R/6_final.gds $R/6_final.v ;;
    lec) look $PY /proj/flow/lec.py $R/1_2_yosys.v $R/6_final.v $BLOCK ;;      # finished netlist = netlist of the synthesis, proved
    rtl) look $PY /proj/flow/lec_rtl.py $R/1_1_yosys_canonicalize.rtlil $R/1_2_yosys.v $BLOCK ;;      # netlist of the synthesis = RTL, proved
    drop) # The two HBF band matrices together exceed 16 GB. Release each before solving the next.
      if [ "$BLOCK" = hbf_die_band ]; then
        run $PY /proj/flow/drop_rails.py "$OR"
      else
        run $OR -exit -no_init -no_splash /proj/flow/drop.tcl
      fi ;;
    # with the host's /usr in place of the image's: compiler, simulator; -O1 for what runs in every cycle, -O0 for what runs once
    # read: the design as the synthesis has read it, beside its RTL, under the tests of the block (gate_test.py --read)
    sim|read) look env MAKEFLAGS="OPT_FAST=-O1 OPT_SLOW=-O0 OPT_GLOBAL=-O1" SIM_OPT=-O1 JOBS=1 python3.13 /proj/flow/gate_test.py $SIM ;;
    prove) run env ORFS_FLOW=/OpenROAD-flow-scripts/flow $PY /proj/flow/drc_prove.py all /work/prove.json /work/*.gds ;;      # rule check against KLayout
    prove_connect) run $PY /proj/flow/connect_prove.py /work/prove_connect.json /work/small.gds /work/small.v ${ERRORS:-150}      # connectivity against KLayout
      [ -s /work/large.gds ] && run $PY /proj/flow/connect_prove.py /work/prove_connect_large.json /work/large.gds /work/large.v 0
      [ -s /work/macros.gds ] && run $PY /proj/flow/connect_prove.py macros /work/prove_connect_macros.json /work/macros.gds "$(ls /work/*.lef)" ${WINDOWS:-160} ;;
    *) say "failed:unknown_step_$s:1"; exit 1 ;;
  esac
done
# First phase over: back into the queue, the whole layout goes on in the same folder where this one ends
[ "$STEPS" = quick ] && { echo "quick:done $(date -u +%m-%d_%H:%M:%S)" >> /work/steps; touch /work/quick.done; rm -f /work/state; exit 0; }
# All is well: the databases of the steps in between can be made again, they take three quarters of the room of a run
[[ " $STEPS " =~ " finish "|" eco "|" ends "|" straps " && " $STEPS " == *" abstract "* ]] && rm -rf /work/objects $R/[2-5]_*.odb $R/6_1_* $R/6_final.def
say done
