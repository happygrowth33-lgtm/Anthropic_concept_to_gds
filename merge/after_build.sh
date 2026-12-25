#!/bin/bash
# the simulator was built out of merge/repo at 9ddfa77: the same files stand in merge/runs/top. Runs the quick list only if the build ended well
S=$S
until grep -q "^rc " merge/log/top.build.log; do sleep 5; done
grep -q "^rc 0" merge/log/top.build.log && exec merge/top_quick.sh "$@"
