#!/bin/bash
# on the frozen set, one after the other, in the order that the coordinator wants; rows with digests go to mg/results
S=$S; W=$S/work_hbf_boot; P="PL_LG=4 BLK_LG=3 LB_W=3 SPARES=2"
export KEEP=1
CASE='first_start|service|warm|cuts' SEED=1-1 $W/mgrun.sh mgc boot $P
cd $W/mg
export PATH=$S/eda/bin:$PATH BUILD_ROOT=$S/build/hbf_boot/mg JOBS=1 PYTHONDONTWRITEBYTECODE=1
bugs() { echo "== $(date -u +%H:%M:%S) $1" >> $W/mg_mut.log; (unset KEEP; BASE='silent_and_back.*no_copy' nice -n 10 python tb/hbf_boot/mutate.py "$1" >> $W/mg_mut.log 2>&1); }
bugs 'all have failed|tables call bad tried|silent planes believed|came from an older|kept the contents repeated|doubted although|nobody is left|as for an erase'
bugs 'newest copy was damaged|program taken as good|news during a copy'
bugs 'oldest copy|copy of a stop stays|pair of the newest one|check sum|another level|never tried|not outnumbered|no copy before run|forgotten by a reset|RAM is filled|lost in the RAM|half a copy|forgotten in a reset|cannot be erased forgotten|one new copy before run with|pair of the first'
CASE='silent_and_back|all_fail_and_back|silent_times|silent_resets|known_' SEED=1-1 $W/mgrun.sh mgs boot $P
(echo "start $(date -u +%H:%M:%S)" > $W/random.time; nice -n 10 python tb/hbf_boot/protocol_random.py > $W/random.log 2>&1; echo "exit $? $(date -u +%H:%M:%S)" >> $W/random.time)
CASE='life|damage|levels|failing|last_pair|program_fails|half_a_stop|damaged_newest|reset_forgets|cattrip_stays|silent$|silent_again|silent_lives|foreign|ram_lost|news_again|lending|reset_beside|reset_before' SEED=1-1 $W/mgrun.sh mgh boot $P
