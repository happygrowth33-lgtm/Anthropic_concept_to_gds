#!/bin/bash
# scene.sh <server folder> <A|B> <name> <func> <fault> <json>: one scene, for the row (which holds the place in the queue)
W="$(cd "$(dirname "$0")" && pwd)"
exec $W/go.sh $3 python $W/trial/ask.py $W/jobs/$1 $2 $3 $W/trial/scenes.py $4 $5 "$6"
