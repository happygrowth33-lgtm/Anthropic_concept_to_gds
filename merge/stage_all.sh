#!/bin/bash
# stage_all.sh: the reader of the flash (hbf_rd_lane) and the staging of the weights (weight_stage), each alone, all cases of the outside review's findings 4.1 to 4.4.
# Runs in the folder of a repository. One line per case; the last line has the form of cocotb's summary, so that run.sh counts it.
n=0; bad=0
one() { n=$((n + 1)); if out=$("$@" 2>&1); then r=ok; else r=FAILED; bad=$((bad + 1)); fi; echo "$r  ${P:+P=\"$P\" }${SEEDS:+SEEDS=\"$SEEDS\" }$*"; grep "^RESULT\|^seed\|WRONG\|rror" <<< "$out" | head -8 | cut -c1-230 | sed 's/^/      /'; }
L="tb/stage/lane.sh rtl/hbf_rd_lane.sv"; W="tb/stage/run.sh"
for m in 0 1 2 4 5; do one $L +mode=$m; done
P="-GLATER_LG=3 -GROUNDS_LG=3" one $L +mode=0 +pages=6 +lat=20
for f in 1 2 3 4 5 6 7 8 9 10 11; do one $L +mode=2 +first=$f +pages=1; done
one $L +mode=2 +burst=0; one $L +mode=2 +mix=1; one $L +mode=2 +burst=0 +mix=1
SEEDS="1 2 3" one $L +mode=3 +pages=300 +quiet=1; SEEDS="4 5" one $L +mode=3 +pages=300 +burst=0 +mix=1 +quiet=1; SEEDS="6 7" one $L +mode=3 +pages=300 +stall_pm=200 +wstall_pm=200 +quiet=1
one $L +mode=5 +burst=0; one $L +mode=5 +mix=1
export P="-GHA_W=6 -GPART_LG=2 -GFIFO_LG=4"; one $W +shape=4 +close_pm=0 +late=20 +hold=20; one $W +shape=4 +close_pm=0 +early=1 +lots=2 +hold=60; one $W +shape=4; P=
for s in 0 1 2 3; do SEEDS="1 2" one $W +shape=$s; done
one $W +early=1 +lots=3; one $W -r +shape=0; one $W -r +shape=2
echo "** TESTS=$n PASS=$((n - bad)) FAIL=$bad SKIP=0"
exit $((bad > 0))
