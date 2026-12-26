#!/bin/bash
# room.sh <run> [rounds]     from the root folder of the repository, with the run unpacked in lay/runs
# Is there a track for every wire? Asks before the routing (10 seconds for a small block, up to an hour for a large one on a busy machine): the global router alone on the database after the clock tree (4_1_cts.odb), without pin access and repairs,
# in a container of its own (1 processor, 4 GB). Nothing in the run changes. It prints how many places of the grid (0.54 um) hold more wires than tracks after every second round.
#   0 at the end        there is room. The flow does 30 rounds and stops with an error when a single place is left (unless the .mk of the block says -allow_congestion, as hbf_dat.mk does)
#   still falling       ask again with 30 rounds
#   no longer falling   no way with these settings, which is not the same as no room: ask the second router, too. The report with places and nets is lay/room/<run>.rpt
# CUGR=1 room.sh <run>  the second router of the tool with 12.5 % held back, as GLOBAL_ROUTE_USE_CUGR=1 makes the flow do. Look at "Wire Ovf" in its table: tracks of wire too many. For comparison: attn_head,
#                       routed without a violation, has 0.00 there and 181 at "Via Ovf". The first router counts M5 above memories at about half of its tracks, so blocks full of memories look fuller than they are
# A bad first round alone says little: hbf_link_dev had 31,217 wires left over after one round and none after 30. The report lists 10,000 places in each direction at most; the last
# line, use and what is left over in all layers, is always complete.
# The quarter of the tracks that the flow holds back is held back here, too. Other shares, as some blocks set them in their *_grt.tcl:  ADJ="M2=0.60 M3=0.50" room.sh ...
run=$1 n=${2:-10}; b=${run%%_asap7_*}; db=$PWD/lay/runs/$run/results/asap7/$b/base; out=$PWD/lay/room; mkdir -p "$out"
[ -s "$db/4_1_cts.odb" ] || { echo "no database after the clock tree in $db (finished blocks keep an empty file)"; exit 1; }
top=$(python3 -c 'import json, sys; k = json.load(open(f"lay/jobs/{sys.argv[1]}.json"))["kv"]; print(k.get("TOP_LAYER") or ("M5" if k.get("HARD") else "M7"))' "$run")
cat > "$out/$run.tcl" <<T
read_db /db/4_1_cts.odb
source /OpenROAD-flow-scripts/flow/platforms/asap7/fastroute.tcl
${CUGR:+set_global_routing_layer_adjustment M2-$top 0.125}
foreach a {$ADJ} { lassign [split \$a =] l v; set_global_routing_layer_adjustment \$l \$v }
global_route ${CUGR:+-use_cugr} -allow_congestion -verbose -congestion_iterations $n -congestion_report_file /out/$run.rpt -congestion_report_iter_step 2
T
rm -f "$out/$run"*.rpt
docker run --rm --name "${NAME:-room_$b}" --cpus 1 -m 4g -v "$db:/db:ro" -v "$out:/out" -e MIN_ROUTING_LAYER=M2 -e MIN_CLK_ROUTING_LAYER=M4 -e MAX_ROUTING_LAYER="$top" -e ROUTING_LAYER_ADJUSTMENT=0.25 "${IMAGE:-openroad/orfs:latest}" \
  bash -c "cd /OpenROAD-flow-scripts/flow && source ../env.sh > /dev/null 2>&1; openroad -exit -no_init -no_splash /out/$run.tcl" > "$out/$run.log" 2>&1 || { tail -5 "$out/$run.log"; exit 1; }
for f in $(ls -v "$out/$run"-*.rpt 2>/dev/null) "$out/$run.rpt"; do [ -f "$f" ] && echo "$(basename "$f" .rpt | sed "s/^$run-\?//;s/^$/end/;s/^\([0-9]\)/round \1/"): $(grep -c 'violation type' "$f") places, $(grep -o 'congestion:[0-9]*' "$f" | awk -F: '{s += $2} END {print s + 0}') wires too many"; done
grep -A12 -E "Final congestion report|CUGR congestion report" "$out/$run.log" | grep -E "^Layer|^Total" | tail -2
