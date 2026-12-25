#!/bin/bash
# look.sh [seconds] : wait until something of mine changes (a run starts, ends or changes its step, a simulation ends, news), at most so long; then a short overview
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); L=$S/build/lay_host
mine='ucie_adapter_wrap_|hbf_mgt_|hbf_route_|hbf_boot_|hbf_sync_all_|hbf_sbreg_|hbf_base_die_fdi_|hbf_cmd_asap7_900'
snap() { for f in $(ls -d lay/runs/* | grep -E "/($mine)"); do echo "$(basename $f) $(cut -d' ' -f1 $f/state 2>/dev/null || echo queued)"; done; tail -1 $L/jobs.log; grep -v "^[0-9:]* host ->" docs/design/layout_news.md | grep -c "host"; }
a=$(snap); t=0; m=${1:-500}
while [ $t -lt $m ]; do sleep 10; t=$((t+10)); [ "$(snap)" = "$a" ] || break; done
date -u +%H:%M; snap | grep -v "^[0-9]*$" | grep -v " done$"; echo "--"; python3 lay/flow/lay.py status "" 2>/dev/null | grep "run:" | cut -c1-106
free -m | awk 'NR==2 {print "free MB", $7} NR==3 {print "swap used", $3}'; df -h /tmp | awk 'NR==2 {print "disk", $4}'
n=$(cat $L/news.at 2>/dev/null || echo 0); sed -n "$((n+1)),\$p" docs/design/layout_news.md | grep -i "host\|> *all\|^[0-9:]* sign" | grep -v "^[0-9:]* host ->" | cut -c1-1200; wc -l < docs/design/layout_news.md > $L/news.at
