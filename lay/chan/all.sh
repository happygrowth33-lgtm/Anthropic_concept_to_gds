#!/bin/bash
# New sources, new simulator of the channel, then all its tests one by one: all.sh <out file>
S=@ROOT@
BUILD_ONLY=1 lay/chan/test.sh new hbf_top top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4; cp $S/build/lay_chan/hbf_top_top.log $S/build/lay_chan/build.log; tail -1 $S/build/lay_chan/build.log | grep -q "^rc 0" || { echo "build failed" > $1; exit 1; }
exec lay/chan/seq.sh $1
