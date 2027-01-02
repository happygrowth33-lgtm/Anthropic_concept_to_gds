#!/bin/bash
# play.sh <server folder> <A|B> <name> <func> <fault> <json>: one scene through the queue, log in logs/<name>.log
W="$(cd "$(dirname "$0")" && pwd)"; S="$(cd "$W/../../../.." && pwd)"
exec $S/dbg/slot $W/go.sh $3 python $W/trial/ask.py $W/jobs/$1 $2 $3 $W/trial/scenes.py $4 $5 "$6"
